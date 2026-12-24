import os
from pathlib import Path
import requests
from dotenv import load_dotenv

load_dotenv()
token = os.getenv("TELEGRAM_BOT_TOKEN")
channel = os.getenv("TELEGRAM_CHANNEL_ID")
if not token or not channel:
    raise SystemExit("Missing Telegram settings")
text = Path(__file__).with_name("post.txt").read_text(encoding="utf-8").strip()
if not text or len(text) > 4096:
    raise SystemExit("Invalid post length")
try:
    response = requests.post(
        f"https://api.telegram.org/bot{token}/sendMessage",
        json={"chat_id": channel, "text": text}, timeout=30)
    result = response.json()
except (requests.RequestException, ValueError):
    raise SystemExit("Telegram connection or response error")
if not response.ok or not result.get("ok"):
    raise SystemExit(f"Telegram error: {result.get('description', 'Unknown error')}")
print("Published. Message ID:", result["result"]["message_id"])
