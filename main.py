import os
import json
import hmac
import hashlib
import sqlite3
import secrets
import requests
from flask import Flask, request, jsonify

BOT_TOKEN = os.environ.get("BOT_TOKEN", "").strip()
WEBHOOK_SECRET = os.environ.get("WEBHOOK_SECRET", "PRIVE_Wallet_2027_Secure_91xK7p").strip()
APP_URL = os.environ.get("APP_URL", "https://mohdshahid93-1.onrender.com").rstrip("/")
DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()
DB_PATH = os.environ.get("DB_PATH", "prive_wallet.db")
NOWPAYMENTS_API_KEY = os.environ.get("NOWPAYMENTS_API_KEY", "").strip()
NOWPAYMENTS_IPN_SECRET = os.environ.get("NOWPAYMENTS_IPN_SECRET", "").strip()
BANNER_FILENAME = "banner.png"
SUPPORT_LINK = "https://t.me/privein"

COINS = {
    "usdttrc20": "USDT (TRC20)",
    "usdtbsc": "USDT (BEP20)",
    "btc": "BTC",
    "eth": "ETH",
    "sol": "SOL",
    "trx": "TRX",
}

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
            balance_usd NUMERIC(18, 2) DEFAULT 0.00,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """)
        db_exec("ALTER TABLE users ADD COLUMN IF NOT EXISTS balance_usd NUMERIC(18, 2) DEFAULT 0.00")
        db_exec("""
        CREATE TABLE IF NOT EXISTS deposits (
            order_id TEXT PRIMARY KEY,
            telegram_id BIGINT,
            amount_usd NUMERIC(18, 2),
            status TEXT DEFAULT 'pending',
            invoice_url TEXT,
            pay_address TEXT,
            pay_amount TEXT,
            pay_currency TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """)
        db_exec("ALTER TABLE deposits ADD COLUMN IF NOT EXISTS pay_address TEXT")
        db_exec("ALTER TABLE deposits ADD COLUMN IF NOT EXISTS pay_amount TEXT")
        db_exec("ALTER TABLE deposits ADD COLUMN IF NOT EXISTS pay_currency TEXT")
    else:
        db_exec("""
        CREATE TABLE IF NOT EXISTS users (
            telegram_id INTEGER PRIMARY KEY,
            username TEXT,
            prive_id TEXT UNIQUE,
            status TEXT DEFAULT 'active',
            kyc_status TEXT DEFAULT 'Not Started',
            balance_usd REAL DEFAULT 0.00,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
        """)
        db_exec("""
        CREATE TABLE IF NOT EXISTS deposits (
            order_id TEXT PRIMARY KEY,
            telegram_id INTEGER,
            amount_usd REAL,
            status TEXT DEFAULT 'pending',
            invoice_url TEXT,
            pay_address TEXT,
            pay_amount TEXT,
            pay_currency TEXT,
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
    symbols = ["BTC", "ETH", "SOL", "TRX", "BNB"]
    lines = []
    headers = {"User-Agent": "Mozilla/5.0"}
    for sym in symbols:
        try:
            r = requests.get(
                f"https://api.coinbase.com/v2/prices/{sym}-USD/spot",
                headers=headers,
                timeout=6,
            )
            price = float(r.json()["data"]["amount"])
            if price >= 100:
                lines.append(f"▸ <b>{sym}:</b> ${price:,.2f}")
            else:
                lines.append(f"▸ <b>{sym}:</b> ${price:,.4f}")
        except Exception:
            lines.append(f"▸ <b>{sym}:</b> N/A")
    return "\n".join(lines)


def create_direct_payment(tg_id, pay_currency, amount_usd):
    if not NOWPAYMENTS_API_KEY:
        return None, "NOWPAYMENTS_API_KEY missing"
    order_id = f"PRV-{tg_id}-{secrets.token_hex(3).upper()}"
    payload = {
        "price_amount": float(amount_usd),
        "price_currency": "usd",
        "pay_currency": pay_currency,
        "order_id": order_id,
        "order_description": f"PRIVE Wallet Deposit (${amount_usd})",
        "ipn_callback_url": f"{APP_URL}/nowpayments/ipn",
    }
    headers = {
        "x-api-key": NOWPAYMENTS_API_KEY,
        "Content-Type": "application/json",
    }
    try:
        r = requests.post(
            "https://api.nowpayments.io/v1/payment",
            headers=headers,
            json=payload,
            timeout=15,
        )
        data = r.json()
        pay_address = data.get("pay_address")
        pay_amount = data.get("pay_amount")
        if pay_address:
            db_exec(
                "INSERT INTO deposits (order_id, telegram_id, amount_usd, status, pay_address, pay_amount, pay_currency) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s)",
                (order_id, tg_id, float(amount_usd), "pending", pay_address, str(pay_amount), pay_currency),
            )
            return {
                "order_id": order_id,
                "pay_address": pay_address,
                "pay_amount": pay_amount,
                "pay_currency": pay_currency,
            }, None
        return None, data.get("message", "Could not generate address")
    except Exception as e:
        return None, str(e)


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
        <span class="badge">Connected · Direct Address Active</span>
      </div>
      <div class="card">
        <p style="margin:0 0 8px;font-weight:600;">Mini App V1</p>
        <p class="sub">Use Telegram menu for instant crypto deposits &amp; live rates.</p>
      </div>
    </body>
    </html>
    """, 200


@app.route("/health")
def health():
    return jsonify({"status": "ok", "db": "postgres" if USE_PG else "sqlite"}), 200


@app.route("/nowpayments/ipn", methods=["POST"])
def nowpayments_ipn():
    data = request.get_json(silent=True) or {}
    if NOWPAYMENTS_IPN_SECRET:
        sig = request.headers.get("x-nowpayments-sig", "")
        sorted_body = json.dumps(data, separators=(",", ":"), sort_keys=True)
        expected = hmac.new(
            NOWPAYMENTS_IPN_SECRET.encode("utf-8"),
            sorted_body.encode("utf-8"),
            hashlib.sha512,
        ).hexdigest()
        if not hmac.compare_digest(sig, expected):
            return jsonify({"ok": False, "error": "invalid signature"}), 403

    order_id = data.get("order_id", "")
    payment_status = data.get("payment_status", "")
    if order_id and payment_status in ("finished", "confirmed"):
        dep = db_exec("SELECT * FROM deposits WHERE order_id = %s", (order_id,), fetch=True)
        if dep and dep["status"] != "paid":
            amount = float(dep["amount_usd"])
            tg_id = dep["telegram_id"]
            db_exec("UPDATE deposits SET status = 'paid' WHERE order_id = %s", (order_id,))
            db_exec(
                "UPDATE users SET balance_usd = COALESCE(balance_usd, 0) + %s WHERE telegram_id = %s",
                (amount, tg_id),
            )
            send_msg(
                tg_id,
                f"◆ <b>Deposit Confirmed</b>\n\n"
                f"▸ <b>Amount:</b> +${amount:,.2f}\n"
                f"▸ <b>Order:</b> <code>{order_id}</code>\n"
                f"▸ Your PRIVE balance has been credited.",
                kb_member(),
            )
    return jsonify({"ok": True}), 200


@app.route("/webhook", methods=["POST"])
def webhook():
    if WEBHOOK_SECRET and request.headers.get("X-Telegram-Bot-Api-Secret-Token", "") != WEBHOOK_SECRET:
        return jsonify({"ok": False}), 403
    update = request.get_json(silent=True) or {}

    if "callback_query" in update:
        cb = update["callback_query"]
        cb_id = cb.get("id")
        data = cb.get("data", "")
        chat_id = ((cb.get("message") or {}).get("chat") or {}).get("id")
        tg_id = (cb.get("from") or {}).get("id")
        tg_post("answerCallbackQuery", {"callback_query_id": cb_id})

        if data.startswith("coin:") and chat_id and tg_id:
            coin_code = data.split(":")[1]
            coin_label = COINS.get(coin_code, coin_code.upper())
            send_msg(
                chat_id,
                f"◆ <b>{coin_label} Deposit</b>\n\nSelect USD amount to generate your wallet address:",
                {
                    "inline_keyboard": [
                        [
                            {"text": "$10", "callback_data": f"pay:{coin_code}:10"},
                            {"text": "$25", "callback_data": f"pay:{coin_code}:25"},
                        ],
                        [
                            {"text": "$50", "callback_data": f"pay:{coin_code}:50"},
                            {"text": "$100", "callback_data": f"pay:{coin_code}:100"},
                        ],
                    ]
                },
            )
        elif data.startswith("pay:") and chat_id and tg_id:
            _, coin_code, amt_str = data.split(":")
            amount = int(amt_str)
            coin_label = COINS.get(coin_code, coin_code.upper())
            res, err = create_direct_payment(tg_id, coin_code, amount)
            if res:
                send_msg(
                    chat_id,
                    f"◆ <b>{coin_label} Deposit Address</b>\n\n"
                    f"▸ <b>Send Exactly:</b> <code>{res['pay_amount']}</code> {coin_label}\n"
                    f"▸ <b>Value:</b> ${amount:.2f} USD\n"
                    f"▸ <b>Order:</b> <code>{res['order_id']}</code>\n\n"
                    f"<b>Tap address to copy:</b>\n"
                    f"<code>{res['pay_address']}</code>\n\n"
                    f"<blockquote>Payment confirms automatically. Only send {coin_label} on the matching network.</blockquote>",
                    kb_member(),
                )
            else:
                send_msg(chat_id, f"◆ <b>Deposit Error</b>\n\n▸ {err}", kb_member())
        return jsonify({"ok": True}), 200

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
            bal = float(user.get("balance_usd") or 0.0)
            prices_text = get_live_prices()
            send_msg(
                chat_id,
                f"◆ <b>Your Balance</b>\n\n"
                f"<b>${bal:,.2f}</b>\n"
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
    elif text == "Deposit":
        user = get_user(tg_id)
        if user:
            send_msg(
                chat_id,
                "◆ <b>Select Deposit Asset</b>\n\nChoose a coin to get your direct deposit address:",
                {
                    "inline_keyboard": [
                        [
                            {"text": "USDT (TRC20)", "callback_data": "coin:usdttrc20"},
                            {"text": "USDT (BEP20)", "callback_data": "coin:usdtbsc"},
                        ],
                        [
                            {"text": "BTC", "callback_data": "coin:btc"},
                            {"text": "ETH", "callback_data": "coin:eth"},
                        ],
                        [
                            {"text": "SOL", "callback_data": "coin:sol"},
                            {"text": "TRX", "callback_data": "coin:trx"},
                        ],
                    ]
                },
            )
        else:
            handle_start(chat_id, tg_id)
    elif text == "Withdraw":
        send_msg(
            chat_id,
            "◆ <b>Withdraw</b>\n\n▸ Coming next — payout integration pending.",
            kb_member(),
        )
    else:
        handle_start(chat_id, tg_id)
    return jsonify({"ok": True}), 200


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
