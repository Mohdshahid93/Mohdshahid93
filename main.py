import os
import json
import sqlite3
import secrets
import requests
from flask import Flask, request, jsonify

BOT_TOKEN = os.environ.get("BOT_TOKEN", "").strip()
WEBHOOK_SECRET = os.environ.get("WEBHOOK_SECRET", "PRIVE_Wallet_2027_Secure_91xK7p").strip()
DB_PATH = os.environ.get("DB_PATH", "prive_wallet.db")
BANNER_FILENAME = "banner.png"
SUPPORT_LINK = "https://t.me/privein"

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
app = Flask(__name__, static_folder=os.path.join(BASE_DIR, "static"), static_url_path="/static")

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db()
    conn.execute("""
    CREATE TABLE IF NOT EXISTS users (
        telegram_id INTEGER PRIMARY KEY,
        username TEXT,
        prive_id TEXT UNIQUE,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    )
    """)
    conn.commit()
    conn.close()

init_db()

def get_user(tg_id):
    conn = get_db()
    row = conn.execute("SELECT * FROM users WHERE telegram_id = ?", (tg_id,)).fetchone()
    conn.close()
    return row

def create_user(tg_id, username):
    existing = get_user(tg_id)
    if existing:
        return existing
    prive_id = f"PRV-{secrets.token_hex(4).upper()}"
    conn = get_db()
    conn.execute("INSERT INTO users (telegram_id, username, prive_id) VALUES (?, ?, ?)", (tg_id, username or "", prive_id))
    conn.commit()
    conn.close()
    return get_user(tg_id)

def kb_guest():
    return {
        "keyboard": [[{"text": "Create ID"}, {"text": "Support"}]],
        "resize_keyboard": True,
        "is_persistent": True,
    }

def kb_member():
    return {
        "keyboard": [
            [{"text": "Balance"}, {"text": "Account"}],
            [{"text": "Deposit"}, {"text": "Withdraw"}],
        ],
        "resize_keyboard": True,
        "is_persistent": True,
    }

def tg_post(method, payload):
    if not BOT_TOKEN:
        return {}
    try:
        return requests.post(f"https://api.telegram.org/bot{BOT_TOKEN}/{method}", json=payload, timeout=30).json()
    except Exception as e:
        print(f"TG {method} error:", e)
        return {}

def send_msg(chat_id, text, reply_markup=None):
    p = {"chat_id": chat_id, "text": text, "parse_mode": "HTML", "disable_web_page_preview": True}
    if reply_markup:
        p["reply_markup"] = reply_markup
    return tg_post("sendMessage", p)

def send_start_photo(chat_id, caption, reply_markup):
    local_path = os.path.join(BASE_DIR, "static", BANNER_FILENAME)
    if BOT_TOKEN and os.path.exists(local_path):
        try:
            with open(local_path, "rb") as f:
                r = requests.post(
                    f"https://api.telegram.org/bot{BOT_TOKEN}/sendPhoto",
                    data={"chat_id": chat_id, "caption": caption, "parse_mode": "HTML", "reply_markup": json.dumps(reply_markup)},
                    files={"photo": f},
                    timeout=30,
                )
            if r.json().get("ok"):
                return
        except Exception as e:
            print("sendPhoto error:", e)
    send_msg(chat_id, caption, reply_markup)

def handle_start(chat_id, tg_id):
    user = get_user(tg_id)
    caption = (
        "<b>PRIVE</b>\n"
        "One private place for your wallet, swaps &amp; protected trades.\n\n"
        "• Hold, send, receive &amp; swap USDT, BTC, ETH &amp; SOL\n"
        "• Built-in escrow &amp; middleman support\n"
        "• Verified groups &amp; future Mini Apps\n\n"
        "<a href=\"https://t.me/privenotices\">News</a>  ·  "
        "<a href=\"https://t.me/privehq\">Community</a>  ·  "
        "<a href=\"https://t.me/prive_network\">Channel</a>"
    )
    send_start_photo(chat_id, caption, kb_member() if user else kb_guest())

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
    text = (msg.get("text") or "").strip()
    tg_user = msg.get("from") or {}
    tg_id = tg_user.get("id")
    if not chat_id or not tg_id:
        return jsonify({"ok": True}), 200

    if text == "/start":
        handle_start(chat_id, tg_id)
    elif text == "Create ID":
        user = create_user(tg_id, tg_user.get("username"))
        send_msg(chat_id, f"<b>PRIVE ID Created</b>\n\nID: <code>{user['prive_id']}</code>\nStatus: Active", kb_member())
    elif text == "Support":
        send_msg(chat_id, f"<b>PRIVE Support</b>\n\nContact: <a href=\"{SUPPORT_LINK}\">@privein</a>", kb_guest() if not get_user(tg_id) else kb_member())
    elif text == "Balance":
        user = get_user(tg_id)
        if user:
            send_msg(chat_id, f"<b>Your Balance</b>\n\n$0.00\n<code>{user['prive_id']}</code>", kb_member())
        else:
            handle_start(chat_id, tg_id)
    elif text == "Account":
        user = get_user(tg_id)
        if user:
            send_msg(chat_id, f"<b>Account</b>\n\nPRIVE ID: <code>{user['prive_id']}</code>\nStatus: Active", kb_member())
        else:
            handle_start(chat_id, tg_id)
    elif text in ("Deposit", "Withdraw"):
        send_msg(chat_id, f"<b>{text}</b>\n\nComing soon — provider integration pending.", kb_member())
    else:
        handle_start(chat_id, tg_id)
    return jsonify({"ok": True}), 200

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
