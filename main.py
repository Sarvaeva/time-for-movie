import os
import requests
from dotenv import load_dotenv

load_dotenv()

token = os.getenv("TELEGRAM_BOT_TOKEN")
channel = os.getenv("TELEGRAM_CHANNEL_ID")

url = f"https://api.telegram.org/bot{token}/sendMessage"

response = requests.post(url, json={
    "chat_id": channel,
    "text": "унга-унга!"
}, timeout=30)

if response.ok:
    print("Публикация отправлена!")
else:
    print("Ошибка:", response.json().get("description"))