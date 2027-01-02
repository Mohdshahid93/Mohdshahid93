import os
import json
import requests
from flask import Flask, request, jsonify

BOT_TOKEN = os.environ.get("BOT_TOKEN", "").strip()
APP_URL = os.environ.get("APP_URL", "https://mohdshahid93-1.onrender.com").strip().rstrip("/")
WEBHOOK_SECRET = os.environ.get("WEBHOOK_SECRET", "PRIVE_Wallet_2027_Secure_91xK7p").strip()
BANNER_FILENAME = "banner.png"

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
app = Flask(__name__, static_folder=os.path.join(BASE_DIR, "static"), static_url_path="/static")

def send_photo(chat_id, caption, reply_markup=None):
    if not BOT_TOKEN:
        return {}
    local_path = os.path.join(BASE_DIR, "static", BANNER_FILENAME)
    data = {"chat_id": chat_id, "caption": caption, "parse_mode": "HTML"}
    if reply_markup:
        data["reply_markup"] = json.dumps(reply_markup)
    try:
        if os.path.exists(local_path):
            with open(local_path, "rb") as f:
                r = requests.post(
                    f"https://api.telegram.org/bot{BOT_TOKEN}/sendPhoto",
                    data=data,
                    files={"photo": f},
                    timeout=30,
                )
            return r.json()
    except Exception as e:
        print("sendPhoto error:", e)
    payload = {
        "chat_id": chat_id,
        "text": caption,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }
    if reply_markup:
        payload["reply_markup"] = reply_markup
    try:
        return requests.post(f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage", json=payload, timeout=30).json()
    except Exception as e:
        print("sendMessage error:", e)
        return {}

def handle_start(chat_id):
    caption = (
        "<b>P R I V E</b>  ·  <code>ECOSYSTEM</code>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "<blockquote>Your private all-in-one digital ecosystem. Hold, send, receive &amp; swap USDT, BTC, ETH, SOL — with escrow &amp; middleman protection.</blockquote>\n\n"
        "<b>CAPABILITIES</b>\n"
        "<code>Wallet</code>  ·  <code>Swap</code>  ·  <code>P2P</code>  ·  <code>Escrow</code>\n"
        "<code>Middleman</code>  ·  <code>Verified Groups</code>  ·  <code>Mini Apps</code>\n\n"
        "<b>FOR GROUP ADMINS</b>\n"
        "Partner with PRIVE for middleman support and safer member deals.\n\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "🔗 <a href=\"https://t.me/privenotices\"><b>News</b></a>   |   "
        "<a href=\"https://t.me/privehq\"><b>Community</b></a>   |   "
        "<a href=\"https://t.me/prive_network\"><b>Channel</b></a>"
    )
    kb = {
        "inline_keyboard": [
            [{"text": "◆  Open PRIVE Wallet", "web_app": {"url": APP_URL}}],
            [{"text": "🆔 Create PRIVE ID", "callback_data": "create_id"}, {"text": "🎧 Support", "url": "https://t.me/privein"}],
        ]
    }
    send_photo(chat_id, caption, kb)

@app.route("/health")
def health():
    return jsonify({"status": "ok"}), 200

@app.route("/webhook", methods=["POST"])
def webhook():
    if WEBHOOK_SECRET and request.headers.get("X-Telegram-Bot-Api-Secret-Token", "") != WEBHOOK_SECRET:
        return jsonify({"ok": False}), 403
    update = request.get_json(silent=True) or {}
    msg = update.get("message") or {}
    chat_id = (msg.get("chat") or {}).get("id")
    if chat_id:
        handle_start(chat_id)
    return jsonify({"ok": True}), 200

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
