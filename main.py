import os
import json
import sqlite3
import secrets
import requests
from flask import Flask, request, jsonify

BOT_TOKEN = os.environ.get("BOT_TOKEN", "").strip()
WEBHOOK_SECRET = os.environ.get("WEBHOOK_SECRET", "PRIVE_Wallet_2027_Secure_91xK7p").strip()
DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()
DB_PATH = os.environ.get("DB_PATH", "prive_wallet.db")
BANNER_FILENAME = "banner.png"
SUPPORT_LINK = "https://t.me/privein"

USE_PG = bool(DATABASE_URL)
if USE_PG:
    import psycopg2
    from psycopg2.extras import RealDictCursor

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
app = Flask(__name__, static_folder=os.path.join(BASE_DIR, "static"), static_url_path="/static")


def get_db():
    if USE_PG:
        return psycopg2.connect(DATABASE_URL, cursor_factory=RealDictCursor)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def db_exec(query, params=(), fetch=False):
    if not USE_PG:
        query = query.replace("%s", "?")
    conn = get_db()
    cur = conn.cursor()
    cur.execute(query, params)
    res = cur.fetchone() if fetch else None
    conn.commit()
    cur.close()
    conn.close()
    return res


def init_db():
    if USE_PG:
        db_exec("""
        CREATE TABLE IF NOT EXISTS users (
            telegram_id BIGINT PRIMARY KEY,
            username TEXT,
            prive_id TEXT UNIQUE,
            status TEXT DEFAULT 'active',
            kyc_status TEXT DEFAULT 'Not Started',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """)
    else:
        db_exec("""
        CREATE TABLE IF NOT EXISTS users (
            telegram_id INTEGER PRIMARY KEY,
            username TEXT,
            prive_id TEXT UNIQUE,
            status TEXT DEFAULT 'active',
            kyc_status TEXT DEFAULT 'Not Started',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
        """)


init_db()


def get_user(tg_id):
    return db_exec("SELECT * FROM users WHERE telegram_id = %s", (tg_id,), fetch=True)


def create_user(tg_id, username):
    existing = get_user(tg_id)
    if existing:
        return existing
    prive_id = f"PRV-{secrets.token_hex(4).upper()}"
    db_exec(
        "INSERT INTO users (telegram_id, username, prive_id) VALUES (%s, %s, %s)",
        (tg_id, username or "", prive_id),
    )
    return get_user(tg_id)


def get_live_prices():
    ids = {
        "BTC": "bitcoin",
        "ETH": "ethereum",
        "SOL": "solana",
        "TRX": "tron",
        "BNB": "binancecoin",
    }
    try:
        r = requests.get(
            "https://api.coingecko.com/api/v3/simple/price",
            params={"ids": ",".join(ids.values()), "vs_currencies": "usd"},
            timeout=8,
        )
        data = r.json()
        lines = []
        for name, cid in ids.items():
            price = float((data.get(cid) or {}).get("usd", 0))
            if price >= 100:
                lines.append(f"▸ <b>{name}:</b> ${price:,.2f}")
            elif price > 0:
                lines.append(f"▸ <b>{name}:</b> ${price:,.4f}")
            else:
                lines.append(f"▸ <b>{name}:</b> N/A")
        return "\n".join(lines)
    except Exception:
        return "▸ Live rates temporarily unavailable"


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
        return requests.post(
            f"https://api.telegram.org/bot{BOT_TOKEN}/{method}",
            json=payload,
            timeout=30,
        ).json()
    except Exception as e:
        print(f"TG {method} error:", e)
        return {}


def send_msg(chat_id, text, reply_markup=None):
    p = {
        "chat_id": chat_id,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }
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
                    data={
                        "chat_id": chat_id,
                        "caption": caption,
                        "parse_mode": "HTML",
                        "reply_markup": json.dumps(reply_markup),
                    },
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
        "<b>PRIVE</b>  ·  <i>Private Digital Ecosystem</i>\n\n"
        "<blockquote>One private place for your wallet, swaps &amp; protected trades.</blockquote>\n\n"
        "▸ Hold, send, receive &amp; swap USDT, BTC, ETH &amp; SOL\n"
        "▸ Built-in escrow &amp; middleman support\n"
        "▸ Verified groups &amp; future Mini Apps\n\n"
        "<a href=\"https://t.me/privenotices\">News</a>  ·  "
        "<a href=\"https://t.me/privehq\">Community</a>  ·  "
        "<a href=\"https://t.me/prive_network\">Channel</a>  ↗"
    )
    send_start_photo(chat_id, caption, kb_member() if user else kb_guest())


@app.route("/")
def mini_app():
    return """
    <!DOCTYPE html>
    <html lang="en">
    <head>
      <meta charset="UTF-8" />
      <meta name="viewport" content="width=device-width, initial-scale=1.0" />
      <title>PRIVE Wallet</title>
      <style>
        body { background:#0b0d10; color:#f4f5f7; font-family:-apple-system,BlinkMacSystemFont,sans-serif; margin:0; padding:24px; }
        .card { background:#14181f; border:1px solid #242a35; border-radius:16px; padding:20px; margin-bottom:16px; }
        .title { font-size:20px; font-weight:700; letter-spacing:1px; margin:0 0 6px; }
        .sub { color:#8b95a5; font-size:13px; margin:0; }
        .bal { font-size:32px; font-weight:700; margin:16px 0 4px; }
        .badge { display:inline-block; font-size:11px; color:#9aa4b2; border:1px solid #2c3442; border-radius:999px; padding:4px 10px; }
      </style>
    </head>
    <body>
      <div class="card">
        <p class="title">◆ PRIVE</p>
        <p class="sub">Private Digital Ecosystem</p>
        <p class="bal">$0.00</p>
        <span class="badge">Connected · PostgreSQL Active</span>
      </div>
      <div class="card">
        <p style="margin:0 0 8px;font-weight:600;">Mini App V1</p>
        <p class="sub">Assets, deposits &amp; withdrawals integration coming next.</p>
      </div>
    </body>
    </html>
    """, 200


@app.route("/health")
def health():
    return jsonify({"status": "ok", "db": "postgres" if USE_PG else "sqlite"}), 200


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
        msg_text = (
            "◆ <b>PRIVE ID Activated</b>\n\n"
            "<blockquote>Welcome to PRIVE. Your private account is ready.</blockquote>\n\n"
            f"▸ <b>ID:</b> <code>{user['prive_id']}</code>\n"
            "▸ <b>Status:</b> Active\n"
            "▸ <b>KYC:</b> Not Started\n\n"
            "Use the menu below or tap <b>Open Wallet</b> to launch the app."
        )
        send_msg(chat_id, msg_text, kb_member())
    elif text == "Support":
        send_msg(
            chat_id,
            f"◆ <b>PRIVE Support</b>\n\n▸ Official Help: <a href=\"{SUPPORT_LINK}\">@privein</a>  ↗",
            kb_guest() if not get_user(tg_id) else kb_member(),
        )
    elif text == "Balance":
        user = get_user(tg_id)
        if user:
            prices_text = get_live_prices()
            send_msg(
                chat_id,
                f"◆ <b>Your Balance</b>\n\n"
                f"<b>$0.00</b>\n"
                f"▸ <code>{user['prive_id']}</code>\n\n"
                f"◆ <b>Live Market Rates</b>\n"
                f"{prices_text}",
                kb_member(),
            )
        else:
            handle_start(chat_id, tg_id)
    elif text == "Account":
        user = get_user(tg_id)
        if user:
            send_msg(
                chat_id,
                f"◆ <b>My Account</b>\n\n"
                f"▸ <b>ID:</b> <code>{user['prive_id']}</code>\n"
                f"▸ <b>Status:</b> {user['status'].title()}\n"
                f"▸ <b>KYC:</b> {user['kyc_status']}",
                kb_member(),
            )
        else:
            handle_start(chat_id, tg_id)
    elif text in ("Deposit", "Withdraw"):
        send_msg(
            chat_id,
            f"◆ <b>{text}</b>\n\n▸ Coming soon — provider integration pending.",
            kb_member(),
        )
    else:
        handle_start(chat_id, tg_id)
    return jsonify({"ok": True}), 200


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
