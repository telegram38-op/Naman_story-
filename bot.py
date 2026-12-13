import os
import re
import json
import asyncio
import subprocess
import requests
from dotenv import load_dotenv
from pyrogram import Client, filters
from pyrogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from pyrogram.errors import MessageNotModified
from mutagen.mp4 import MP4

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN", "9082003026:AAGJ4cU0bQysTVqYrKn2kTkBov3Z3iQFiMM")
API_ID = int(os.getenv("API_ID", 32156800))
API_HASH = os.getenv("API_HASH", "73fbf3673dd59fd129a9937ca11c00d2")
EMAIL = os.getenv("SITE_EMAIL", "anilk242843@gmail.com")
PASSWORD = os.getenv("SITE_PASSWORD", "ROHIT12345")

BASE_URL = "https://www.namanstorybook.in"
R2_BASE_URL = "https://pub-795a8fae95aa4ddc826cae8c72cdc09b.r2.dev"

session = requests.Session()
session.headers.update({
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Referer": f"{BASE_URL}/",
    "Accept": "application/json, text/plain, */*"
})

app = Client("naman_bot", api_id=API_ID, api_hash=API_HASH, bot_token=BOT_TOKEN)

STORY_STORE = {}
EPISODE_STORE = {}
USER_STATE = {}
CANCEL_FLAGS = {}
TRACKER_FILE = "autoset_data.json"
TRACKER_RUNNING = False


def log(msg):
    print(msg, flush=True)


def load_tracker():
    if os.path.exists(TRACKER_FILE):
        try:
            with open(TRACKER_FILE, "r") as f:
                return json.load(f)
        except Exception:
            return {}
    return {}


def save_tracker(data):
    with open(TRACKER_FILE, "w") as f:
        json.dump(data, f, indent=4)


async def safe_edit(message, text):
    try:
        if message.text != text:
            await message.edit_text(text)
    except MessageNotModified:
        pass
    except Exception:
        pass


def resolve_media_url(val):
    if not val or not isinstance(val, str):
        return None
    val = val.strip()
    if val.startswith("http://") or val.startswith("https://"):
        return val
    if val.startswith("/"):
        clean = val.lstrip("/")
        if clean.startswith("audio/") or clean.startswith("images/"):
            return f"{R2_BASE_URL}/{clean}"
        return f"{BASE_URL}/{clean}"
    return f"{R2_BASE_URL}/{val.lstrip('/')}"


def login_to_site():
    session.cookies.clear()
    session.headers.pop("Authorization", None)
    login_urls = [f"{BASE_URL}/api/auth/login", f"{BASE_URL}/api/login"]
    payload = {"email": EMAIL, "password": PASSWORD}
    for url in login_urls:
        try:
            res = session.post(url, json=payload, timeout=15)
            log(f"[LOGIN] {url} -> Status: {res.status_code}")
            if res.status_code in [200, 201]:
                if not session.cookies.get("access_token"):
                    try:
                        data = res.json()
                        if isinstance(data, dict):
                            acc = data.get("accessToken") or data.get("access_token") or data.get("token")
                            if acc:
                                session.headers["Authorization"] = f"Bearer {acc}"
                    except Exception:
                        pass
                return True
        except Exception as e:
            log(f"[LOGIN ERR]: {e}")
    return False


def fetch_all_stories():
    try:
        res = session.get(f"{BASE_URL}/api/stories", timeout=15)
        if res.status_code == 200:
            data = res.json()
            return data if isinstance(data, list) else data.get("stories", [])
    except Exception:
        pass
    return []


def get_full_story_details(identifier):
    story_obj = None
    stories = fetch_all_stories()
    for s in stories:
        if str(s.get("id")) == str(identifier) or str(s.get("slug")) == str(identifier):
            story_obj = s
            break

    slug = story_obj.get("slug") if story_obj and story_obj.get("slug") else identifier
    s_id = story_obj.get("id") if story_obj and story_obj.get("id") else identifier

    endpoints = [
        f"{BASE_URL}/api/stories/{s_id}",
        f"{BASE_URL}/api/stories/{slug}",
        f"{BASE_URL}/api/series/{s_id}",
        f"{BASE_URL}/api/series/{slug}"
    ]
    for ep_url in endpoints:
        try:
            r = session.get(ep_url, timeout=15)
            if r.status_code == 200:
                detail = r.json()
                if isinstance(detail, dict):
                    inner = detail.get("series") or detail.get("story") or detail.get("data") or detail
                    if isinstance(inner, dict) and inner.get("episodes"):
                        return inner
        except Exception:
            pass

    return story_obj


def extract_episode_meta(ep, idx, fallback_cover=None):
    if not isinstance(ep, dict):
        return str(ep), f"Ep {idx}", f"Episode {idx}", resolve_media_url(fallback_cover)

    ep_id = str(ep.get("id") or "")
    raw_title = (ep.get("title") or "").strip()
    ep_num = ep.get("episodeNumber")
    ep_end = ep.get("episodeEnd")
    ep_label = (ep.get("episodeLabel") or "").strip()

    if ep_label:
        num_str = ep_label
    elif ep_num and ep_end and str(ep_num) != str(ep_end):
        num_str = f"{ep_num}-{ep_end}"
    elif ep_num:
        num_str = str(ep_num)
    else:
        num_str = str(idx)

    clean_num = num_str.lstrip("Ee")
    btn_label = f"E{clean_num}"

    if raw_title:
        if clean_num not in raw_title:
            full_title = f"{clean_num}. {raw_title}"
        else:
            full_title = raw_title
    else:
        full_title = f"Episode {clean_num}"

    raw_thumb = ep.get("thumbnail") or ep.get("coverImage") or ep.get("image")
    ep_image = resolve_media_url(raw_thumb) if raw_thumb else resolve_media_url(fallback_cover)

    return ep_id, btn_label, full_title, ep_image


def get_audio_candidates(ep_id, ep_obj=None):
    candidates = []
    debug_notes = []

    raw_audio = ep_obj.get("audioUrl") if isinstance(ep_obj, dict) else None
    log(f"[EPISODE FIELDS] id={ep_id} | audioUrl={raw_audio}")

    candidates.append(f"{BASE_URL}/api/episodes/{ep_id}/audio")

    if isinstance(raw_audio, str) and raw_audio.strip():
        resolved = resolve_media_url(raw_audio.strip())
        if resolved and resolved not in candidates:
            candidates.append(resolved)
    else:
        debug_notes.append("audioUrl=None in list (using /audio stream)")

    api_urls = [
        f"{BASE_URL}/api/episodes/{ep_id}/audio-url",
        f"{BASE_URL}/api/episodes/{ep_id}"
    ]
    for api_url in api_urls:
        try:
            res = session.get(api_url, timeout=15)
            if res.status_code == 200:
                try:
                    d = res.json()
                    if isinstance(d, dict):
                        inner = d.get("data") or d.get("episode") or d
                        u = d.get("audioUrl") or d.get("url") or d.get("signedUrl") or (inner.get("audioUrl") if isinstance(inner, dict) else None)
                        if isinstance(u, str) and u.strip():
                            res_u = resolve_media_url(u.strip())
                            if res_u and res_u not in candidates:
                                candidates.append(res_u)
                except Exception:
                    txt = res.text.strip().strip('"')
                    if txt.startswith("http") and txt not in candidates:
                        candidates.append(txt)
            else:
                debug_notes.append(f"{api_url.split('/')[-1]}:{res.status_code}")
        except Exception:
            pass

    return candidates, " | ".join(debug_notes)


def try_download_candidates(candidates, out_path):
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Referer": f"{BASE_URL}/"
    }
    for url in candidates:
        for attempt in range(2):
            try:
                if os.path.exists(out_path):
                    os.remove(out_path)
                with session.get(url, headers=headers, stream=True, timeout=(15, 240)) as r:
                    if r.status_code in [401, 403] and attempt == 0:
                        log(f"[AUDIO AUTH] {r.status_code} on {url}, re-logging in...")
                        login_to_site()
                        continue
                    if r.status_code == 200:
                        with open(out_path, "wb") as f:
                            for chunk in r.iter_content(chunk_size=1024 * 256):
                                if chunk:
                                    f.write(chunk)
                        if os.path.exists(out_path) and os.path.getsize(out_path) > 5000:
                            return True, url
                        else:
                            log(f"[DL EMPTY/SMALL] {url}")
                    else:
                        log(f"[DL STATUS] {url} -> {r.status_code}")
                        break
            except Exception as e:
                log(f"[DL TRY FAIL] {url} -> {e}")
                if attempt == 0:
                    continue
                break
    return False, None


def download_image_file(url, out_path):
    for getter in [requests.get, session.get]:
        try:
            with getter(url, headers={"User-Agent": "Mozilla/5.0"}, stream=True, timeout=25) as r:
                if r.status_code == 200:
                    with open(out_path, "wb") as f:
                        for chunk in r.iter_content(chunk_size=1024 * 128):
                            if chunk:
                                f.write(chunk)
                    if os.path.exists(out_path) and os.path.getsize(out_path) > 500:
                        return True
        except Exception:
            pass
    return False


def convert_to_m4a_compressed(input_file, output_m4a):
    if not os.path.exists(input_file) or os.path.getsize(input_file) < 1000:
        return None
    try:
        cmd = [
            "ffmpeg", "-y", "-i", input_file,
            "-c:a", "aac", "-b:a", "64k",
            "-vn", output_m4a
        ]
        subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
        if os.path.exists(output_m4a) and os.path.getsize(output_m4a) > 1000:
            return output_m4a
    except Exception as e:
        log(f"[FFMPEG ERR]: {e}")
    return input_file if os.path.exists(input_file) and os.path.getsize(input_file) > 1000 else None


def get_audio_duration_seconds(file_path, fallback_dur=0):
    try:
        audio = MP4(file_path)
        return int(audio.info.length)
    except Exception:
        return int(fallback_dur or 0)


async def process_and_send_episode(chat_id, ep_obj, idx, story_title, story_cover=None):
    ep_id, btn_label, full_ep_title, ep_image_url = extract_episode_meta(ep_obj, idx, story_cover)

    status = await app.send_message(chat_id, f"⏳ **{full_ep_title}** fetch ho raha hai...\n*(Rokne ke liye /cancel bhejein)*")
    candidates, debug_info = get_audio_candidates(ep_id, ep_obj)

    if not candidates:
        await safe_edit(
            status,
            f"❌ **{full_ep_title}** ka audio link server par available nahi hai.\n"
            f"🔍 `Info: {debug_info}`"
        )
        return

    safe_name = re.sub(r'[\\/*?:"<>|]', "", full_ep_title).strip().replace(" ", "_")
    raw_file = f"temp_{ep_id}.mp3"
    m4a_file = f"{safe_name}.m4a"
    thumb_file = f"thumb_{ep_id}.jpg"

    try:
        await safe_edit(status, f"⬇️ Downloading **{full_ep_title}**...")
        ok, used_url = try_download_candidates(candidates, raw_file)

        if not ok:
            await safe_edit(
                status,
                f"❌ **{full_ep_title}** download nahi ho saka (timeout ya server response issue).\n"
                f"🔗 `Tried: {candidates}`"
            )
            return

        await safe_edit(status, f"⚡ M4A 64k compression...")
        final_file = convert_to_m4a_compressed(raw_file, m4a_file)

        if not final_file or not os.path.exists(final_file) or os.path.getsize(final_file) < 1000:
            await safe_edit(status, f"❌ **{full_ep_title}** ki audio file valid nahi ban payi.")
            return

        api_dur = ep_obj.get("duration", 0) if isinstance(ep_obj, dict) else 0
        duration_sec = get_audio_duration_seconds(final_file, api_dur)
        mins, secs = divmod(duration_sec, 60)
        duration_text = f"{mins:02d}:{secs:02d}"
        size_mb = os.path.getsize(final_file) / (1024 * 1024)

        if ep_image_url:
            if download_image_file(ep_image_url, thumb_file):
                try:
                    await app.send_photo(
                        chat_id=chat_id,
                        photo=thumb_file,
                        caption=(
                            f"🎬 **{full_ep_title}**\n"
                            f"📖 **Series:** {story_title}\n"
                            f"🏷️ **Episode:** `{btn_label}`"
                        )
                    )
                except Exception as e:
                    log(f"Photo send err: {e}")

        await safe_edit(status, f"⬆️ Uploading **{full_ep_title}**...")
        await app.send_audio(
            chat_id=chat_id,
            audio=final_file,
            title=full_ep_title,
            performer=story_title,
            duration=duration_sec,
            thumb=thumb_file if os.path.exists(thumb_file) else None,
            caption=(
                f"🎵 **{full_ep_title}**\n"
                f"📖 **Story:** {story_title}\n"
                f"⏱ **Duration:** `{duration_text}`\n"
                f"📦 **Size:** `{size_mb:.2f} MB`"
            )
        )
        await status.delete()

    except Exception as e:
        await safe_edit(status, f"⚠️ Error ({full_ep_title}): {e}")
    finally:
        for f in [raw_file, m4a_file, thumb_file]:
            if os.path.exists(f):
                try:
                    os.remove(f)
                except Exception:
                    pass


async def background_auto_tracker():
    while True:
        await asyncio.sleep(600)
        try:
            tracker = load_tracker()
            for s_id, data in list(tracker.items()):
                chat_id = data.get("chat_id")
                known_ids = set(data.get("known_ep_ids", []))
                story = get_full_story_details(s_id)
                if not story:
                    continue

                episodes = story.get("episodes", [])
                new_found = False

                for idx, ep in enumerate(episodes, start=1):
                    ep_id = str(ep.get("id") if isinstance(ep, dict) else ep)
                    if ep_id not in known_ids:
                        _, _, full_title, _ = extract_episode_meta(ep, idx, story.get("coverImage"))
                        await app.send_message(
                            chat_id,
                            f"🔔 **New Episode Released!**\n📖 **{story.get('title')}**\n🎬 `{full_title}`"
                        )
                        await process_and_send_episode(chat_id, ep, idx, story.get("title"), story.get("coverImage"))
                        known_ids.add(ep_id)
                        new_found = True

                if new_found:
                    data["known_ep_ids"] = list(known_ids)
                    data["last_count"] = len(episodes)
                    save_tracker(tracker)
        except Exception as e:
            log(f"Tracker error: {e}")


@app.on_message(filters.command("start"))
async def start_cmd(client, message):
    global TRACKER_RUNNING
    if not TRACKER_RUNNING:
        TRACKER_RUNNING = True
        asyncio.create_task(background_auto_tracker())

    await message.reply_text(
        "🎧 **Naman Story Book Bot**\n\n"
        "• Story search karne ke liye naam bhejein (e.g. `demon`).\n"
        "• Chal rahe download ko rokne ke liye: `/cancel` ya `/stop`\n"
        "• Auto-Set list aur band karne ke liye: `/tracker`\n"
        "• Saare Auto-Set ek sath hatane ke liye: `/stopauto`"
    )


@app.on_message(filters.command(["cancel", "stop"]))
async def cancel_cmd(client, message):
    chat_id = message.chat.id
    user_id = message.from_user.id
    CANCEL_FLAGS[chat_id] = True
    USER_STATE.pop(user_id, None)
    await message.reply_text("🛑 **Stopped!** Chal raha batch download aur active selection cancel kar diya gaya hai.")


@app.on_message(filters.command(["stopauto", "untrack"]))
async def stop_auto_cmd(client, message):
    args = message.text.split(maxsplit=1)
    tracker = load_tracker()
    if not tracker:
        await message.reply_text("ℹ️ Koi bhi story Auto-Set par nahi hai.")
        return

    if len(args) == 1:
        save_tracker({})
        await message.reply_text("🛑 **Saare Auto-Set trackers band kar diye gaye hain!**")
        return

    query = args[1].strip().lower()
    removed = []
    for s_id in list(tracker.keys()):
        title = tracker[s_id].get("title", "").lower()
        if query in s_id.lower() or query in title:
            removed.append(tracker[s_id].get("title", s_id))
            del tracker[s_id]

    save_tracker(tracker)
    if removed:
        await message.reply_text(f"🛑 Auto-Set hataya gaya: **{', '.join(removed)}**")
    else:
        await message.reply_text("❌ Is naam ki koi story Auto-Set me nahi mili. `/tracker` dekhein.")


@app.on_message(filters.command("autoset"))
async def autoset_cmd(client, message):
    global TRACKER_RUNNING
    if not TRACKER_RUNNING:
        TRACKER_RUNNING = True
        asyncio.create_task(background_auto_tracker())

    args = message.text.split(maxsplit=1)
    if len(args) < 2:
        await message.reply_text("Usage: `/autoset <story_name ya slug>`\nBand karne ke liye: `/tracker` ya `/stopauto`")
        return

    query = args[1].strip()
    story = get_full_story_details(query)
    if not story:
        await message.reply_text("❌ Story nahi mili. Sahi slug ya ID daalein.")
        return

    s_id = str(story.get("id") or query)
    episodes = story.get("episodes", [])
    ep_ids = [str(ep.get("id") if isinstance(ep, dict) else ep) for ep in episodes]

    tracker = load_tracker()
    tracker[s_id] = {
        "title": story.get("title"),
        "chat_id": message.chat.id,
        "last_count": len(episodes),
        "known_ep_ids": ep_ids
    }
    save_tracker(tracker)

    btn = InlineKeyboardMarkup([[InlineKeyboardButton("❌ Stop Auto-Set", callback_data=f"unauto_{s_id}")]])
    await message.reply_text(
        f"✅ **Auto-Set Activated!**\n\n"
        f"📖 **Story:** {story.get('title')}\n"
        f"🔢 **Current Episodes:** {len(episodes)}",
        reply_markup=btn
    )


@app.on_message(filters.command("tracker"))
async def tracker_cmd(client, message):
    tracker = load_tracker()
    if not tracker:
        await message.reply_text("ℹ️ Koi bhi story Auto-Set par nahi hai.")
        return

    text = "📋 **Active Auto-Trackers:**\n*(Band karne ke liye neeche button dabayein)*\n\n"
    buttons = []
    for s_id, d in tracker.items():
        title = d.get("title", s_id)
        text += f"• **{title}** ({d.get('last_count')} Eps)\n"
        buttons.append([InlineKeyboardButton(f"❌ Stop: {title}", callback_data=f"unauto_{s_id}")])

    buttons.append([InlineKeyboardButton("🗑️ Stop All Auto-Sets", callback_data="unauto_ALL")])
    await message.reply_text(text, reply_markup=InlineKeyboardMarkup(buttons))


@app.on_callback_query(filters.regex(r"^unauto_"))
async def handle_unauto_callback(client, callback_query):
    target = callback_query.data.split("_", 1)[1]
    tracker = load_tracker()

    if target == "ALL":
        save_tracker({})
        await callback_query.answer("Saare Auto-Set band kar diye gaye!", show_alert=True)
        await safe_edit(callback_query.message, "🛑 **Saare Auto-Set trackers band kar diye gaye hain.**")
        return

    if target in tracker:
        title = tracker[target].get("title", target)
        del tracker[target]
        save_tracker(tracker)
        await callback_query.answer(f"Stopped: {title}", show_alert=True)
        await safe_edit(callback_query.message, f"🛑 **{title}** ka Auto-Set band kar diya gaya hai.")
    else:
        await callback_query.answer("Yeh pehle hi band ho chuka hai.", show_alert=True)


@app.on_message(filters.text & ~filters.command(["start", "autoset", "tracker", "cancel", "stop", "stopauto", "untrack"]))
async def handle_search_or_range(client, message):
    global TRACKER_RUNNING
    if not TRACKER_RUNNING:
        TRACKER_RUNNING = True
        asyncio.create_task(background_auto_tracker())

    user_id = message.from_user.id
    chat_id = message.chat.id
    text = message.text.strip()

    if user_id in USER_STATE:
        state = USER_STATE[user_id]
        episodes = state["episodes"]
        story_title = state["title"]
        cover_image = state["cover"]

        selected_eps = []
        if "-" in text and all(p.strip().isdigit() for p in text.split("-", 1)):
            s_no, e_no = map(int, text.split("-", 1))
            if 1 <= s_no <= len(episodes) and e_no <= len(episodes):
                for idx in range(s_no, e_no + 1):
                    selected_eps.append((idx, episodes[idx - 1]))
            else:
                for idx, ep in enumerate(episodes, 1):
                    _, btn_l, full_t, _ = extract_episode_meta(ep, idx)
                    if text.lower() in full_t.lower() or text.lower() in btn_l.lower():
                        selected_eps.append((idx, ep))

        elif text.isdigit():
            val = int(text)
            if 1 <= val <= len(episodes):
                selected_eps.append((val, episodes[val - 1]))
            else:
                for idx, ep in enumerate(episodes, 1):
                    _, btn_l, full_t, _ = extract_episode_meta(ep, idx)
                    if text in full_t or text in btn_l:
                        selected_eps.append((idx, ep))

        if selected_eps:
            CANCEL_FLAGS[chat_id] = False
            for idx, ep_data in selected_eps:
                if CANCEL_FLAGS.get(chat_id):
                    await message.reply_text("🛑 **Download Cancelled!**")
                    break
                await process_and_send_episode(chat_id, ep_data, idx, story_title, cover_image)
            return

    status = await message.reply_text("🔍 Search kiya ja raha hai...")
    all_stories = fetch_all_stories()
    matches = [s for s in all_stories if text.lower() in s.get("title", "").lower() or text.lower() in s.get("slug", "").lower()]

    if not matches:
        await safe_edit(status, f"❌ '{text}' naam ki story nahi mili.")
        return

    buttons = []
    for s in matches[:10]:
        s_id = str(s.get("id"))
        STORY_STORE[s_id] = s
        label = s.get("title") + (f" ({s.get('category')})" if s.get('category') else "")
        buttons.append([InlineKeyboardButton(label, callback_data=f"sel_{s_id}")])

    await status.delete()
    await message.reply_text(f"**Search Result For...**\n`{text}`\n\n👇 Story chunein:", reply_markup=InlineKeyboardMarkup(buttons))


@app.on_callback_query(filters.regex(r"^sel_"))
async def handle_story_click(client, callback_query):
    try:
        await callback_query.answer()
    except Exception:
        pass

    story_id = callback_query.data.split("_", 1)[1]
    story = get_full_story_details(story_id) or STORY_STORE.get(story_id)
    if not story:
        return

    STORY_STORE[story_id] = story
    title = story.get("title", "Story")
    category = story.get("category", "Hindi")
    cover_image = story.get("coverImage")
    episodes = story.get("episodes", [])

    for idx, ep in enumerate(episodes, 1):
        if isinstance(ep, dict) and ep.get("id"):
            EPISODE_STORE[str(ep.get("id"))] = {
                "ep": ep,
                "idx": idx,
                "story_title": title,
                "cover": cover_image
            }

    USER_STATE[callback_query.from_user.id] = {
        "title": title,
        "episodes": episodes,
        "cover": cover_image
    }

    tracker = load_tracker()
    is_tracked = story_id in tracker

    caption = (
        f"📖 **{title}**\n\n"
        f"🗣️ **Language:** {category}\n"
        f"📊 **Total Available Episodes:** {len(episodes)}\n\n"
        f"📌 **Send episode number or range to start download.**\n"
        f"• *Examples: 1 or 1-5 or 1002*\n"
        f"• *Send `/cancel` anytime to stop*"
    )

    auto_btn = (
        InlineKeyboardButton("❌ Stop Auto-Set", callback_data=f"unauto_{story_id}")
        if is_tracked else
        InlineKeyboardButton("🔔 Auto-Set New Episodes", callback_data=f"auto_{story_id}")
    )

    buttons = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("All Episodes", callback_data=f"all_{story_id}"),
            InlineKeyboardButton("Select Episodes", callback_data=f"page_1_{story_id}")
        ],
        [auto_btn]
    ])

    if cover_image:
        await callback_query.message.reply_photo(photo=cover_image, caption=caption, reply_markup=buttons)
    else:
        await callback_query.message.reply_text(text=caption, reply_markup=buttons)


@app.on_callback_query(filters.regex(r"^auto_"))
async def handle_auto_button(client, callback_query):
    story_id = callback_query.data.split("_", 1)[1]
    story = STORY_STORE.get(story_id) or get_full_story_details(story_id)
    if not story:
        await callback_query.answer("Story load nahi hui!", show_alert=True)
        return

    episodes = story.get("episodes", [])
    ep_ids = [str(ep.get("id") if isinstance(ep, dict) else ep) for ep in episodes]
    tracker = load_tracker()
    tracker[story_id] = {
        "title": story.get("title"),
        "chat_id": callback_query.message.chat.id,
        "last_count": len(episodes),
        "known_ep_ids": ep_ids
    }
    save_tracker(tracker)
    await callback_query.answer("✅ Auto-Set Activated!", show_alert=True)

    stop_btn = InlineKeyboardMarkup([[InlineKeyboardButton("❌ Stop Auto-Set", callback_data=f"unauto_{story_id}")]])
    await callback_query.message.reply_text(
        f"🔔 **{story.get('title')}** ko Auto-Download par set kar diya gaya hai (Current: {len(episodes)} Eps).\n"
        f"Jab bhi naya episode aayega, bot khud bhej dega!",
        reply_markup=stop_btn
    )


@app.on_callback_query(filters.regex(r"^all_"))
async def handle_all_episodes(client, callback_query):
    try:
        await callback_query.answer("All Episodes Download shuru...")
    except Exception:
        pass
    chat_id = callback_query.message.chat.id
    CANCEL_FLAGS[chat_id] = False

    story_id = callback_query.data.split("_", 1)[1]
    story = STORY_STORE.get(story_id) or get_full_story_details(story_id)
    if not story:
        return
    episodes = story.get("episodes", [])
    for idx, ep in enumerate(episodes, 1):
        if CANCEL_FLAGS.get(chat_id):
            await app.send_message(chat_id, "🛑 **All Episodes Download Cancelled!**")
            break
        await process_and_send_episode(chat_id, ep, idx, story.get("title"), story.get("coverImage"))


@app.on_callback_query(filters.regex(r"^page_"))
async def handle_select_episodes_grid(client, callback_query):
    try:
        await callback_query.answer()
    except Exception:
        pass
    parts = callback_query.data.split("_", 2)
    page = int(parts[1])
    story_id = parts[2]
    story = STORY_STORE.get(story_id) or get_full_story_details(story_id)
    if not story:
        return
    episodes = story.get("episodes", [])
    title = story.get("title", "Story")
    cover_image = story.get("coverImage")

    per_page = 10
    total_pages = (len(episodes) + per_page - 1) // per_page
    start = (page - 1) * per_page
    end = start + per_page
    current_eps = episodes[start:end]

    buttons = []
    for idx, ep in enumerate(current_eps, start=start + 1):
        ep_id, _, full_title, _ = extract_episode_meta(ep, idx)
        EPISODE_STORE[str(ep_id)] = {
            "ep": ep,
            "idx": idx,
            "story_title": title,
            "cover": cover_image
        }
        buttons.append([InlineKeyboardButton(f"▶️ {full_title}", callback_data=f"epdl_{ep_id}")])

    nav = []
    if page > 1:
        nav.append(InlineKeyboardButton("⬅️ Prev", callback_data=f"page_{page-1}_{story_id}"))
    if page < total_pages:
        nav.append(InlineKeyboardButton("Next ➡️", callback_data=f"page_{page+1}_{story_id}"))
    if nav:
        buttons.append(nav)

    await callback_query.message.reply_text(
        f"🎬 **{title} - Episodes List (Page {page}/{total_pages}):**",
        reply_markup=InlineKeyboardMarkup(buttons)
    )


@app.on_callback_query(filters.regex(r"^epdl_"))
async def handle_single_episode(client, callback_query):
    try:
        await callback_query.answer("Downloading episode...")
    except Exception:
        pass
    ep_id = callback_query.data.split("_", 1)[1]
    cached = EPISODE_STORE.get(str(ep_id))
    if cached:
        await process_and_send_episode(
            callback_query.message.chat.id,
            cached["ep"],
            cached["idx"],
            cached["story_title"],
            cached["cover"]
        )
    else:
        await process_and_send_episode(
            callback_query.message.chat.id,
            {"id": ep_id, "title": f"Episode {ep_id}"},
            1,
            "Naman Story",
            None
        )


login_to_site()
log(">>> Naman Story Bot v10 (Extended Stream Timeout + Safe File Check) is READY!")
app.run()
