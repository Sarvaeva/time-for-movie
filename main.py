import os
import re
from html import unescape
from pathlib import Path
import requests
from dotenv import load_dotenv

load_dotenv()
token = os.getenv("TELEGRAM_BOT_TOKEN")
channel = os.getenv("TELEGRAM_CHANNEL_ID")
if not token or not channel:
    raise SystemExit("Missing Telegram settings")

text = Path(__file__).with_name("post.txt").read_text(encoding="utf-8").strip()
payload = {"chat_id": channel}
if text.startswith("#!html\n"):
    text = text.partition("\n")[2].strip()
    payload["parse_mode"] = "HTML"
    visible_text = unescape(re.sub(r"<[^>]+>", "", text))
else:
    visible_text = text
if not visible_text.strip() or len(visible_text) > 4096:
    raise SystemExit("Invalid post length")
payload["text"] = text

try:
    response = requests.post(
        f"https://api.telegram.org/bot{token}/sendMessage",
        json=payload, timeout=30)
    result = response.json()
except (requests.RequestException, ValueError):
    raise SystemExit("Telegram connection or response error")
if not response.ok or not result.get("ok"):
    raise SystemExit(f"Telegram error: {result.get('description', 'Unknown error')}")
print("Published. Message ID:", result["result"]["message_id"])

# Public message links are optional: private/numeric channels may have no username.
chat_username = result['result'].get('chat', {}).get('username')
if chat_username and re.fullmatch(r'[A-Za-z0-9_]+', chat_username):
    print(f"Published link: https://t.me/{chat_username}/{result['result']['message_id']}")
