import requests
from config import Config


def send_message(chat_id, text, reply_markup=None):
    if not Config.BOT_TOKEN:
        return None
    payload = {
        "chat_id": chat_id,
        "text": text,
        "parse_mode": "HTML",
    }
    if reply_markup:
        payload["reply_markup"] = reply_markup

    resp = requests.post(
        f"https://api.telegram.org/bot{Config.BOT_TOKEN}/sendMessage",
        json=payload,
        timeout=15,
    )
    resp.raise_for_status()
    return resp.json()


def main_menu_keyboard():
    return {
        "keyboard": [
            [{"text": "💰 Balance"}, {"text": "📊 Assets"}],
            [{"text": "📥 Deposit"}, {"text": "📤 Withdraw"}],
            [{"text": "🔐 Security"}, {"text": "💬 Support"}],
            [
                {
                    "text": "🚀 Open PRIVE Wallet",
                    "web_app": {"url": Config.WEBAPP_URL},
                }
            ],
        ],
        "resize_keyboard": True,
    }
