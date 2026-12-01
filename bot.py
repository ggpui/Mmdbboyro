import os
import re
import time
import base64
import logging

import httpx
from telegram import Update
from telegram.ext import Application, MessageHandler, ContextTypes, filters

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("filebot")

BOT_TOKEN = os.environ["BOT_TOKEN"]
GITHUB_TOKEN = os.environ["GITHUB_TOKEN"]
GITHUB_REPO = os.environ["GITHUB_REPO"]  # مثلا: username/my-repo
GITHUB_BRANCH = os.getenv("GITHUB_BRANCH", "main")
FOLDER = "files"
MAX_SIZE = 20 * 1024 * 1024  # محدودیت دانلود بات تلگرام: ۲۰ مگابایت

# آیدی عددی کاربرهای مجاز (با کاما جدا کن). خالی = همه (پیشنهاد نمی‌شود)
ALLOWED = {int(x) for x in os.getenv("ALLOWED_USER_IDS", "").split(",") if x.strip()}

GH_HEADERS = {
    "Authorization": f"Bearer {GITHUB_TOKEN}",
    "Accept": "application/vnd.github+json",
    "X-GitHub-Api-Version": "2022-11-28",
}


def safe_name(name: str) -> str:
    name = os.path.basename(name)
    return re.sub(r"[^\w.\-() \u0600-\u06FF]", "_", name) or "file"


async def upload_to_github(name: str, data: bytes) -> str:
    async with httpx.AsyncClient(timeout=120) as client:
        path = f"{FOLDER}/{name}"
        url = f"https://api.github.com/repos/{GITHUB_REPO}/contents/{path}"

        # اگر فایلی با همین اسم هست، اسم جدید با timestamp بساز
        r = await client.get(url, headers=GH_HEADERS, params={"ref": GITHUB_BRANCH})
        if r.status_code == 200:
            name = f"{int(time.time())}_{name}"
            path = f"{FOLDER}/{name}"
            url = f"https://api.github.com/repos/{GITHUB_REPO}/contents/{path}"

        payload = {
            "message": f"Add {name} via Telegram bot",
            "content": base64.b64encode(data).decode(),
            "branch": GITHUB_BRANCH,
        }
        r = await client.put(url, headers=GH_HEADERS, json=payload)
        r.raise_for_status()
        return path


async def handle_file(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.message
    user = update.effective_user

    if ALLOWED and user.id not in ALLOWED:
        await msg.reply_text("⛔ اجازه استفاده نداری.")
        return

    if msg.document:
        f = msg.document
        name = f.file_name or f.file_unique_id
    elif msg.photo:
        f = msg.photo[-1]
        name = f"{f.file_unique_id}.jpg"
    elif msg.video:
        f = msg.video
        name = f.file_name or f"{f.file_unique_id}.mp4"
    elif msg.audio:
        f = msg.audio
        name = f.file_name or f"{f.file_unique_id}.mp3"
    elif msg.voice:
        f = msg.voice
        name = f"{f.file_unique_id}.ogg"
    else:
        return

    if f.file_size and f.file_size > MAX_SIZE:
        await msg.reply_text("⚠️ حجم فایل بیشتر از ۲۰ مگابایته و بات تلگرام نمی‌تونه دانلودش کنه.")
        return

    status = await msg.reply_text("⏳ در حال آپلود...")
    try:
        tg_file = await f.get_file()
        data = bytes(await tg_file.download_as_bytearray())
        path = await upload_to_github(safe_name(name), data)
        await status.edit_text(f"✅ آپلود شد: {path}")
    except httpx.HTTPStatusError as e:
        log.exception("GitHub error")
        await status.edit_text(f"❌ خطای گیت‌هاب: {e.response.status_code}")
    except Exception:
        log.exception("Unexpected error")
        await status.edit_text("❌ خطا در آپلود فایل.")


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("هر فایلی بفرستی داخل پوشه files ریپوی گیت‌هاب ذخیره می‌کنم 📁")


def main():
    app = Application.builder().token(BOT_TOKEN).build()
    app.add_handler(MessageHandler(filters.COMMAND, start))
    app.add_handler(
        MessageHandler(
            filters.Document.ALL | filters.PHOTO | filters.VIDEO | filters.AUDIO | filters.VOICE,
            handle_file,
        )
    )
    app.run_polling()


if __name__ == "__main__":
    main()
