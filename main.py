import os
import json
import time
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
CHANGENOW_API_KEY = os.environ.get("CHANGENOW_API_KEY", "").strip()
ADMIN_ID = int(os.environ.get("ADMIN_ID", "7224721473"))
BANNER_FILENAME = "banner.png"
SUPPORT_LINK = "https://t.me/privein"

COINS = {
    "usdttrc20": "USDT (TRC20)",
    "usdtbsc": "USDT (BEP20)",
    "usdterc20": "USDT (ERC20)",
    "usdtsol": "USDT (SOL)",
    "usdcerc20": "USDC (ERC20)",
    "btc": "BTC",
    "eth": "ETH",
    "sol": "SOL",
    "trx": "TRX",
    "bnbbsc": "BNB (BEP20)",
    "ltc": "LTC",
    "ton": "TON",
}

SWAP_COINS = ["BTC", "ETH", "SOL", "TRX", "BNB"]

CN_MAP = {
    "USDT": ("usdt", "trx"),
    "BTC": ("btc", "btc"),
    "ETH": ("eth", "eth"),
    "SOL": ("sol", "sol"),
    "TRX": ("trx", "trx"),
    "BNB": ("bnb", "bsc"),
}

USE_PG = bool(DATABASE_URL)
if USE_PG:
    import psycopg2
    from psycopg2.extras import RealDictCursor

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
app = Flask(__name__, static_folder=os.path.join(BASE_DIR, "static"), static_url_path="/static")
_PRICE_CACHE = {"ts": 0.0, "data": {}}


def get_db():
    if USE_PG:
        return psycopg2.connect(DATABASE_URL, cursor_factory=RealDictCursor)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def db_exec(query, params=(), fetch=False, fetchall=False):
    if not USE_PG:
        query = query.replace("%s", "?")
    conn = get_db()
    cur = conn.cursor()
    cur.execute(query, params)
    if fetchall:
        res = cur.fetchall()
    elif fetch:
        res = cur.fetchone()
    else:
        res = None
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
        CREATE TABLE IF NOT EXISTS user_addresses (
            telegram_id BIGINT,
            pay_currency TEXT,
            pay_address TEXT,
            order_id TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (telegram_id, pay_currency)
        )
        """)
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
        db_exec("""
        CREATE TABLE IF NOT EXISTS swaps (
            swap_id TEXT PRIMARY KEY,
            telegram_id BIGINT,
            from_coin TEXT,
            to_coin TEXT,
            usd_amount NUMERIC(18, 2),
            to_amount NUMERIC(24, 8),
            rate NUMERIC(18, 6),
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """)
        db_exec("""
        CREATE TABLE IF NOT EXISTS swap_sessions (
            telegram_id BIGINT PRIMARY KEY,
            to_coin TEXT,
            usd_amount NUMERIC(18, 2),
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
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
            balance_usd REAL DEFAULT 0.00,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
        """)
        db_exec("""
        CREATE TABLE IF NOT EXISTS user_addresses (
            telegram_id INTEGER,
            pay_currency TEXT,
            pay_address TEXT,
            order_id TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (telegram_id, pay_currency)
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
        db_exec("""
        CREATE TABLE IF NOT EXISTS swaps (
            swap_id TEXT PRIMARY KEY,
            telegram_id INTEGER,
            from_coin TEXT,
            to_coin TEXT,
            usd_amount REAL,
            to_amount REAL,
            rate REAL,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
        """)
        db_exec("""
        CREATE TABLE IF NOT EXISTS swap_sessions (
            telegram_id INTEGER PRIMARY KEY,
            to_coin TEXT,
            usd_amount REAL,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
        """)


init_db()
def get_user(tg_id):
    return db_exec("SELECT * FROM users WHERE telegram_id = %s", (tg_id,), fetch=True)


def find_user_any(identifier):
    s = identifier.strip().lstrip("@")
    if s.isdigit():
        return db_exec("SELECT * FROM users WHERE telegram_id = %s", (int(s),), fetch=True)
    if s.upper().startswith("PRV-"):
        return db_exec("SELECT * FROM users WHERE UPPER(prive_id) = %s", (s.upper(),), fetch=True)
    return db_exec("SELECT * FROM users WHERE LOWER(username) = %s", (s.lower(),), fetch=True)


def create_user(tg_id, username):
    existing = get_user(tg_id)
    if existing:
        return existing, False
    prive_id = f"PRV-{secrets.token_hex(4).upper()}"
    db_exec(
        "INSERT INTO users (telegram_id, username, prive_id) VALUES (%s, %s, %s)",
        (tg_id, username or "", prive_id),
    )
    return get_user(tg_id), True


def get_user_holdings(tg_id):
    rows = db_exec(
        "SELECT to_coin, COALESCE(SUM(to_amount), 0) AS qty FROM swaps WHERE telegram_id = %s GROUP BY to_coin",
        (tg_id,),
        fetchall=True,
    ) or []
    out = {sym: 0.0 for sym in SWAP_COINS}
    for r in rows:
        out[r["to_coin"]] = float(r["qty"] or 0.0)
    return out


def get_user_history(tg_id):
    deps = db_exec(
        "SELECT order_id AS id, amount_usd, pay_currency AS asset, status, created_at FROM deposits WHERE telegram_id = %s ORDER BY created_at DESC LIMIT 10",
        (tg_id,),
        fetchall=True,
    ) or []
    sws = db_exec(
        "SELECT swap_id AS id, usd_amount, to_coin, to_amount, created_at FROM swaps WHERE telegram_id = %s ORDER BY created_at DESC LIMIT 10",
        (tg_id,),
        fetchall=True,
    ) or []
    items = []
    for d in deps:
        items.append({
            "type": "Deposit",
            "title": f"+${float(d['amount_usd'] or 0):.2f} {d['asset'] or 'USD'}",
            "sub": str(d["id"]),
            "status": str(d["status"] or "paid").upper(),
        })
    for s in sws:
        items.append({
            "type": "Swap",
            "title": f"${float(s['usd_amount'] or 0):.2f} → {float(s['to_amount'] or 0):.4f} {s['to_coin']}",
            "sub": str(s["id"]),
            "status": "DONE",
        })
    return items[:15]


def get_live_prices_dict():
    now = time.time()
    if _PRICE_CACHE["data"] and (now - _PRICE_CACHE["ts"]) < 60:
        return _PRICE_CACHE["data"]
    out = {}
    for sym in SWAP_COINS:
        try:
            r = requests.get(
                f"https://api.coinbase.com/v2/prices/{sym}-USD/spot",
                headers={"User-Agent": "Mozilla/5.0"},
                timeout=2.5,
            )
            out[sym] = float(r.json()["data"]["amount"])
        except Exception:
            if sym in _PRICE_CACHE["data"]:
                out[sym] = _PRICE_CACHE["data"][sym]
    if out:
        _PRICE_CACHE["ts"] = now
        _PRICE_CACHE["data"] = out
    return out


def cn_estimate(from_sym, to_sym, amount):
    if not CHANGENOW_API_KEY:
        return None, "Swap engine unavailable"
    fc, fn = CN_MAP.get(from_sym, (from_sym.lower(), from_sym.lower()))
    tc, tn = CN_MAP.get(to_sym, (to_sym.lower(), to_sym.lower()))
    try:
        r = requests.get(
            "https://api.changenow.io/v2/exchange/estimated-amount",
            headers={"x-changenow-api-key": CHANGENOW_API_KEY},
            params={
                "fromCurrency": fc,
                "toCurrency": tc,
                "fromNetwork": fn,
                "toNetwork": tn,
                "fromAmount": str(amount),
                "flow": "standard",
            },
            timeout=3,
        )
        data = r.json()
        if "toAmount" in data:
            return float(data["toAmount"]), None
        return None, data.get("message", "Pair/amount unavailable")
    except Exception as e:
        return None, str(e)


def cn_create_exchange(from_sym, to_sym, amount, payout_address):
    if not CHANGENOW_API_KEY:
        return None, "Swap engine unavailable"
    fc, fn = CN_MAP.get(from_sym, (from_sym.lower(), from_sym.lower()))
    tc, tn = CN_MAP.get(to_sym, (to_sym.lower(), to_sym.lower()))
    payload = {
        "fromCurrency": fc,
        "toCurrency": tc,
        "fromNetwork": fn,
        "toNetwork": tn,
        "fromAmount": str(amount),
        "address": payout_address.strip(),
        "flow": "standard",
    }
    try:
        r = requests.post(
            "https://api.changenow.io/v2/exchange",
            headers={"x-changenow-api-key": CHANGENOW_API_KEY, "Content-Type": "application/json"},
            json=payload,
            timeout=4,
        )
        data = r.json()
        if data.get("id") and data.get("payinAddress"):
            return data, None
        return None, data.get("message", "Could not create swap order")
    except Exception as e:
        return None, str(e)


def cn_get_status(exchange_id):
    if not CHANGENOW_API_KEY:
        return None, "Swap engine unavailable"
    try:
        r = requests.get(
            "https://api.changenow.io/v2/exchange/by-id",
            headers={"x-changenow-api-key": CHANGENOW_API_KEY},
            params={"id": exchange_id},
            timeout=3,
        )
        return r.json(), None
    except Exception as e:
        return None, str(e)


def set_swap_session(tg_id, to_coin, usd_amount):
    db_exec("DELETE FROM swap_sessions WHERE telegram_id = %s", (tg_id,))
    db_exec(
        "INSERT INTO swap_sessions (telegram_id, to_coin, usd_amount) VALUES (%s, %s, %s)",
        (tg_id, to_coin, usd_amount),
    )


def get_swap_session(tg_id):
    return db_exec("SELECT * FROM swap_sessions WHERE telegram_id = %s", (tg_id,), fetch=True)


def clear_swap_session(tg_id):
    db_exec("DELETE FROM swap_sessions WHERE telegram_id = %s", (tg_id,))


def get_or_create_permanent_address(tg_id, pay_currency):
    saved = db_exec(
        "SELECT * FROM user_addresses WHERE telegram_id = %s AND pay_currency = %s",
        (tg_id, pay_currency),
        fetch=True,
    )
    if saved and saved.get("pay_address"):
        return saved["pay_address"], None
    if not NOWPAYMENTS_API_KEY:
        return None, "Deposit service unavailable"
    order_id = f"PRV-{tg_id}-{pay_currency.upper()}-PERM"
    payload = {
        "price_amount": 15.0,
        "price_currency": "usd",
        "pay_currency": pay_currency,
        "order_id": order_id,
        "order_description": f"PRIVE Permanent {pay_currency.upper()} Address",
        "ipn_callback_url": f"{APP_URL}/nowpayments/ipn",
    }
    try:
        r = requests.post(
            "https://api.nowpayments.io/v1/payment",
            headers={"x-api-key": NOWPAYMENTS_API_KEY, "Content-Type": "application/json"},
            json=payload,
            timeout=4,
        )
        data = r.json()
        pay_address = data.get("pay_address")
        if pay_address:
            db_exec(
                "INSERT INTO user_addresses (telegram_id, pay_currency, pay_address, order_id) VALUES (%s, %s, %s, %s)",
                (tg_id, pay_currency, pay_address, order_id),
            )
            return pay_address, None
        return None, data.get("message", "Network temporarily unavailable")
    except Exception as e:
        return None, str(e)


def kb_guest():
    return {"keyboard": [[{"text": "Create ID"}, {"text": "Support"}]], "resize_keyboard": True, "is_persistent": True}


def kb_member():
    return {
        "keyboard": [
            [{"text": "Balance"}, {"text": "Account"}],
            [{"text": "Deposit"}, {"text": "Withdraw"}],
            [{"text": "Swap"}, {"text": "Support"}],
        ],
        "resize_keyboard": True,
        "is_persistent": True,
    }


def kb_wallet_inline():
    return {
        "inline_keyboard": [
            [{"text": "Withdraw", "callback_data": "wl:withdraw"}, {"text": "Deposit", "callback_data": "dep:back"}],
            [{"text": "↗ Check All on Mini App", "web_app": {"url": APP_URL}}],
        ]
    }


def kb_deposit_networks():
    return {
        "inline_keyboard": [
            [{"text": "USDT · TRC20", "callback_data": "net:usdttrc20"}, {"text": "USDT · BEP20", "callback_data": "net:usdtbsc"}],
            [{"text": "USDT · ERC20", "callback_data": "net:usdterc20"}, {"text": "USDT · SOL", "callback_data": "net:usdtsol"}],
            [{"text": "USDC · ERC20", "callback_data": "net:usdcerc20"}, {"text": "BTC", "callback_data": "net:btc"}],
            [{"text": "ETH", "callback_data": "net:eth"}, {"text": "SOL", "callback_data": "net:sol"}],
            [{"text": "TRX", "callback_data": "net:trx"}, {"text": "BNB · BEP20", "callback_data": "net:bnbbsc"}],
            [{"text": "LTC", "callback_data": "net:ltc"}, {"text": "TON", "callback_data": "net:ton"}],
        ]
    }


def kb_swap_coins():
    return {
        "inline_keyboard": [
            [{"text": "USDT → BTC", "callback_data": "sw:BTC"}, {"text": "USDT → ETH", "callback_data": "sw:ETH"}],
            [{"text": "USDT → SOL", "callback_data": "sw:SOL"}, {"text": "USDT → TRX", "callback_data": "sw:TRX"}],
            [{"text": "USDT → BNB", "callback_data": "sw:BNB"}],
        ]
    }


def tg_post(method, payload):
    if not BOT_TOKEN:
        return {}
    try:
        return requests.post(f"https://api.telegram.org/bot{BOT_TOKEN}/{method}", json=payload, timeout=5).json()
    except Exception as e:
        print(f"TG {method} error:", e)
        return {}


def send_msg(chat_id, text, reply_markup=None):
    p = {"chat_id": chat_id, "text": text, "parse_mode": "HTML", "disable_web_page_preview": True}
    if reply_markup:
        p["reply_markup"] = reply_markup
    return tg_post("sendMessage", p)


def notify_admin(text):
    if ADMIN_ID:
        send_msg(ADMIN_ID, text)


def edit_msg(chat_id, message_id, text, reply_markup=None):
    p = {"chat_id": chat_id, "message_id": message_id, "text": text, "parse_mode": "HTML", "disable_web_page_preview": True}
    if reply_markup:
        p["reply_markup"] = reply_markup
    return tg_post("editMessageText", p)


def send_start_photo(chat_id, caption, reply_markup):
    local_path = os.path.join(BASE_DIR, "static", BANNER_FILENAME)
    if BOT_TOKEN and os.path.exists(local_path):
        try:
            with open(local_path, "rb") as f:
                r = requests.post(
                    f"https://api.telegram.org/bot{BOT_TOKEN}/sendPhoto",
                    data={"chat_id": chat_id, "caption": caption, "parse_mode": "HTML", "reply_markup": json.dumps(reply_markup)},
                    files={"photo": f},
                    timeout=6,
                )
            if r.json().get("ok"):
                return
        except Exception as e:
            print("sendPhoto error:", e)
    send_msg(chat_id, caption, reply_markup)


def format_wallet_card(user):
    usdt = float(user.get("balance_usd") or 0.0)
    h = get_user_holdings(user["telegram_id"])
    prices = get_live_prices_dict()
    total_usd = usdt + sum(h[sym] * prices.get(sym, 0.0) for sym in SWAP_COINS)
    return (
        f"◆ <b>PRIVE ID:</b> <code>{user['prive_id']}</code>\n"
        f"<b>Available Balance:</b> ${total_usd:,.2f}\n\n"
        f"▸ <b>USDT:</b> {usdt:,.2f}\n"
        f"▸ <b>BTC:</b> {h['BTC']:.6f}\n"
        f"▸ <b>ETH:</b> {h['ETH']:.6f}\n"
        f"▸ <b>SOL:</b> {h['SOL']:.4f}\n"
        f"▸ <b>TRX:</b> {h['TRX']:.2f}\n"
        f"▸ <b>BNB:</b> {h['BNB']:.4f}\n\n"
        f"<i>Tap below to deposit, withdraw, or open Mini App.</i>"
    )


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
@app.route("/api/me")
def api_me():
    tg_id_str = request.args.get("tg_id", "").strip()
    prices = get_live_prices_dict()
    if not tg_id_str.isdigit():
        return jsonify({"ok": False, "balance_usd": 0.0, "usdt_balance": 0.0, "prive_id": "Guest", "kyc_status": "Not Started", "status": "Guest", "holdings": {}, "history": [], "prices": prices})
    user = get_user(int(tg_id_str))
    if not user:
        return jsonify({"ok": False, "balance_usd": 0.0, "usdt_balance": 0.0, "prive_id": "Not Registered", "kyc_status": "Not Started", "status": "Guest", "holdings": {}, "history": [], "prices": prices})
    usdt = float(user.get("balance_usd") or 0.0)
    h = get_user_holdings(int(tg_id_str))
    total_usd = usdt + sum(h[sym] * prices.get(sym, 0.0) for sym in SWAP_COINS)
    return jsonify({
        "ok": True,
        "prive_id": user["prive_id"],
        "status": user.get("status", "active").title(),
        "kyc_status": user.get("kyc_status", "Not Started"),
        "balance_usd": total_usd,
        "usdt_balance": usdt,
        "holdings": h,
        "history": get_user_history(int(tg_id_str)),
        "prices": prices,
    })


@app.route("/api/deposit_address")
def api_deposit_address():
    tg_id_str = request.args.get("tg_id", "").strip()
    coin = request.args.get("coin", "usdttrc20").strip()
    if not tg_id_str.isdigit():
        return jsonify({"ok": False, "error": "Open inside Telegram"}), 400
    addr, err = get_or_create_permanent_address(int(tg_id_str), coin)
    if addr:
        return jsonify({"ok": True, "address": addr, "label": COINS.get(coin, coin.upper())})
    return jsonify({"ok": False, "error": err or "Unavailable"}), 400


@app.route("/api/swap_estimate")
def api_swap_estimate():
    sym = request.args.get("to", "BTC").strip().upper()
    amt = request.args.get("amount", "25").strip()
    est, err = cn_estimate("USDT", sym, amt)
    if est is not None:
        return jsonify({"ok": True, "to_amount": est})
    return jsonify({"ok": False, "error": err or "Unavailable"}), 400


@app.route("/api/swap_create", methods=["POST"])
def api_swap_create():
    data = request.get_json(silent=True) or {}
    tg_id = data.get("tg_id")
    sym = str(data.get("to", "BTC")).upper()
    amt = float(data.get("amount", 0) or 0)
    addr = str(data.get("address", "")).strip()
    if not tg_id or not str(tg_id).isdigit():
        return jsonify({"ok": False, "error": "Open inside Telegram"}), 400
    if len(addr) < 18 or " " in addr:
        return jsonify({"ok": False, "error": f"Enter a valid {sym} receiving address"}), 400
    ex, err = cn_create_exchange("USDT", sym, amt, addr)
    if err or not ex:
        return jsonify({"ok": False, "error": err or "Order failed"}), 400
    u = get_user(int(tg_id)) or {}
    notify_admin(f"◆ <b>ADMIN ALERT · MINI APP SWAP</b>\n\n▸ <b>User:</b> <code>{u.get('prive_id', tg_id)}</code>\n▸ <b>Order ID:</b> <code>{ex['id']}</code>\n▸ <b>Pair:</b> {amt:.2f} USDT → {sym}")
    return jsonify({"ok": True, "order_id": ex["id"], "payin_address": ex["payinAddress"], "to_amount": ex.get("toAmount", "0")})


@app.route("/")
def mini_app():
    return """
    <!DOCTYPE html>
    <html lang="en">
    <head>
      <meta charset="UTF-8" />
      <meta name="viewport" content="width=device-width, initial-scale=1.0" />
      <title>PRIVE Wallet</title>
      <script src="https://telegram.org/js/telegram-web-app.js"></script>
      <style>
        :root { --bg:#080c14; --card:#101726; --border:#1f2a40; --blue:#3574e2; --text:#f3f6fb; --muted:#7f8ea8; }
        * { box-sizing:border-box; }
        body { background:var(--bg); color:var(--text); font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif; margin:0; padding:16px 16px 86px; }
        .top { display:flex; justify-content:space-between; align-items:center; margin-bottom:14px; }
        .brand { font-size:16px; font-weight:700; letter-spacing:2px; }
        .pill { font-size:11px; color:#b9c7df; background:var(--card); border:1px solid var(--border); border-radius:999px; padding:5px 11px; }
        .screen { display:none; }
        .screen.active { display:block; }
        .card { background:var(--card); border:1px solid var(--border); border-radius:18px; padding:16px; margin-bottom:12px; }
        .bal { font-size:36px; font-weight:700; margin:8px 0 4px; letter-spacing:-.5px; }
        .lbl { color:var(--muted); font-size:12px; margin:0; }
        .btn-primary { width:100%; background:var(--blue); color:#fff; border:none; border-radius:14px; padding:13px; font-size:14px; font-weight:600; cursor:pointer; margin-top:10px; }
        .btn-ghost { width:100%; background:#151e31; color:var(--text); border:1px solid var(--border); border-radius:14px; padding:12px; font-size:13px; font-weight:600; cursor:pointer; }
        .grid3 { display:grid; grid-template-columns:repeat(3,1fr); gap:8px; margin-top:14px; }
        .row { display:flex; justify-content:space-between; align-items:center; padding:11px 0; border-bottom:1px solid #182236; }
        .row:last-child { border-bottom:none; padding-bottom:2px; }
        .sym { font-weight:600; font-size:14px; }
        .sub { color:var(--muted); font-size:11px; margin-top:2px; }
        .val { text-align:right; font-size:14px; font-weight:600; }
        select, input { width:100%; background:#0b111d; color:var(--text); border:1px solid var(--border); border-radius:12px; padding:12px; font-size:14px; margin-top:8px; }
        .addr { background:#0b111d; border:1px solid var(--border); border-radius:12px; padding:12px; word-break:break-all; font-family:monospace; font-size:12px; margin-top:10px; }
        .nav { position:fixed; bottom:10px; left:12px; right:12px; background:#0e1524; border:1px solid var(--border); border-radius:18px; display:grid; grid-template-columns:repeat(5,1fr); padding:6px; gap:4px; }
        .nav button { background:transparent; color:var(--muted); border:none; border-radius:12px; padding:9px 2px; font-size:11px; font-weight:600; cursor:pointer; }
        .nav button.active { background:#18233a; color:#fff; }
      </style>
    </head>
    <body>
      <div class="top">
        <div class="brand">◆ PRIVE</div>
        <div class="pill" id="statusBadge">Connecting</div>
      </div>

      <div id="scr-home" class="screen active">
        <div class="card">
          <p class="lbl">Total Portfolio Balance</p>
          <p class="bal" id="balance">$0.00</p>
          <p class="lbl" id="priveId">ID: Loading...</p>
          <div class="grid3">
            <button class="btn-primary" style="margin:0" onclick="go('deposit')">Deposit</button>
            <button class="btn-ghost" onclick="go('swap')">Swap</button>
            <button class="btn-ghost" onclick="openSupport()">Support</button>
          </div>
        </div>
        <div class="card">
          <p class="lbl" style="margin-bottom:8px;font-weight:600;color:#d6e0f0">Your Assets</p>
          <div id="homeAssets"><p class="sub">Loading...</p></div>
        </div>
      </div>

      <div id="scr-deposit" class="screen">
        <div class="card">
          <p class="sym">Deposit Funds</p>
          <p class="sub">Select coin & network to load your permanent address.</p>
          <select id="depCoin">
            <option value="usdttrc20">USDT (TRC20)</option>
            <option value="usdtbsc">USDT (BEP20)</option>
            <option value="usdterc20">USDT (ERC20)</option>
            <option value="usdtsol">USDT (SOL)</option>
            <option value="btc">BTC</option>
            <option value="eth">ETH</option>
            <option value="sol">SOL</option>
            <option value="trx">TRX</option>
            <option value="bnbbsc">BNB (BEP20)</option>
            <option value="ltc">LTC</option>
            <option value="ton">TON</option>
          </select>
          <button class="btn-primary" onclick="loadDepositAddr()">Show Deposit Address</button>
          <div id="depOut"></div>
        </div>
      </div>

      <div id="scr-swap" class="screen">
        <div class="card">
          <p class="sym">Instant On-Chain Swap</p>
          <p class="sub">Send USDT (TRC20) → Receive crypto directly in your wallet.</p>
          <select id="swCoin">
            <option value="BTC">USDT → BTC</option>
            <option value="ETH">USDT → ETH</option>
            <option value="SOL">USDT → SOL</option>
            <option value="TRX">USDT → TRX</option>
            <option value="BNB">USDT → BNB</option>
          </select>
          <input id="swAmt" type="number" value="25" min="10" placeholder="Amount in USDT" />
          <button class="btn-ghost" style="margin-top:8px" onclick="getQuote()">Get Live Quote</button>
          <p id="swQuote" class="sub" style="margin-top:8px;color:#b9c7df"></p>
          <input id="swAddr" type="text" placeholder="Your receiving wallet address" />
          <button class="btn-primary" onclick="createSwapOrder()">Create Swap Order</button>
          <div id="swOut"></div>
        </div>
      </div>

      <div id="scr-history" class="screen">
        <div class="card">
          <p class="sym" style="margin-bottom:8px">Transaction History</p>
          <div id="histList"><p class="sub">No transactions yet.</p></div>
        </div>
      </div>

      <div id="scr-account" class="screen">
        <div class="card">
          <p class="sym">Account & Security</p>
          <div class="row"><span class="sub">PRIVE ID</span><span class="val" id="accId">-</span></div>
          <div class="row"><span class="sub">Status</span><span class="val" id="accStatus">-</span></div>
          <div class="row"><span class="sub">KYC</span><span class="val" id="accKyc">-</span></div>
          <button class="btn-primary" onclick="openSupport()">Contact Official Support</button>
        </div>
      </div>

      <div class="nav">
        <button class="active" id="nav-home" onclick="go('home')">Home</button>
        <button id="nav-deposit" onclick="go('deposit')">Deposit</button>
        <button id="nav-swap" onclick="go('swap')">Swap</button>
        <button id="nav-history" onclick="go('history')">History</button>
        <button id="nav-account" onclick="go('account')">Account</button>
      </div>

      <script>
        const tg = window.Telegram && window.Telegram.WebApp;
        if (tg) { tg.ready(); tg.expand(); }
        const tgId = (tg && tg.initDataUnsafe && tg.initDataUnsafe.user && tg.initDataUnsafe.user.id) || "";
        function go(name) {
          document.querySelectorAll(".screen").forEach(s => s.classList.remove("active"));
          document.querySelectorAll(".nav button").forEach(b => b.classList.remove("active"));
          document.getElementById("scr-" + name).classList.add("active");
          document.getElementById("nav-" + name).classList.add("active");
        }
        function openSupport() {
          if (tg) tg.openTelegramLink("https://t.me/privein");
          else window.open("https://t.me/privein", "_blank");
        }
        function copyTxt(t) {
          navigator.clipboard && navigator.clipboard.writeText(t);
          if (tg) tg.showAlert("Address copied!");
        }
        function loadDepositAddr() {
          const coin = document.getElementById("depCoin").value;
          const out = document.getElementById("depOut");
          out.innerHTML = '<p class="sub">Loading address...</p>';
          fetch("/api/deposit_address?tg_id=" + encodeURIComponent(tgId) + "&coin=" + encodeURIComponent(coin))
            .then(r => r.json()).then(d => {
              if (!d.ok) { out.innerHTML = '<p class="sub">' + (d.error || "Error") + '</p>'; return; }
              out.innerHTML = '<div class="addr">' + d.address + '</div><button class="btn-ghost" style="margin-top:8px" onclick="copyTxt(\'' + d.address + '\')">Copy ' + d.label + ' Address</button>';
            });
        }
        function getQuote() {
          const to = document.getElementById("swCoin").value;
          const amt = document.getElementById("swAmt").value;
          const el = document.getElementById("swQuote");
          el.innerText = "Fetching live rate...";
          fetch("/api/swap_estimate?to=" + encodeURIComponent(to) + "&amount=" + encodeURIComponent(amt))
            .then(r => r.json()).then(d => {
              el.innerText = d.ok ? ("Estimated Receive: ~" + Number(d.to_amount).toFixed(6) + " " + to) : (d.error || "Unavailable");
            });
        }
        function createSwapOrder() {
          const to = document.getElementById("swCoin").value;
          const amount = document.getElementById("swAmt").value;
          const address = document.getElementById("swAddr").value.trim();
          const out = document.getElementById("swOut");
          out.innerHTML = '<p class="sub">Creating secure order...</p>';
          fetch("/api/swap_create", {
            method: "POST",
            headers: {"Content-Type":"application/json"},
            body: JSON.stringify({tg_id: tgId, to: to, amount: amount, address: address})
          }).then(r => r.json()).then(d => {
            if (!d.ok) { out.innerHTML = '<p class="sub">' + (d.error || "Failed") + '</p>'; return; }
            out.innerHTML = '<p class="sub" style="margin-top:10px;color:#b9c7df">Order ID: ' + d.order_id + ' · Send ' + amount + ' USDT (TRC20) to:</p><div class="addr">' + d.payin_address + '</div><button class="btn-ghost" style="margin-top:8px" onclick="copyTxt(\'' + d.payin_address + '\')">Copy Send Address</button>';
          });
        }
        fetch("/api/me?tg_id=" + encodeURIComponent(tgId))
          .then(r => r.json()).then(d => {
            document.getElementById("priveId").innerText = "ID: " + (d.prive_id || "Guest");
            document.getElementById("accId").innerText = d.prive_id || "-";
            document.getElementById("accStatus").innerText = d.status || "-";
            document.getElementById("accKyc").innerText = d.kyc_status || "-";
            document.getElementById("balance").innerText = "$" + Number(d.balance_usd || 0).toLocaleString(undefined,{minimumFractionDigits:2,maximumFractionDigits:2});
            document.getElementById("statusBadge").innerText = d.ok ? "● Live" : "Guest";
            const p = d.prices || {}, h = d.holdings || {}, usdt = Number(d.usdt_balance || 0);
            let aHtml = '<div class="row"><div><div class="sym">USDT</div><div class="sub">Tether USD</div></div><div class="val">' + usdt.toFixed(2) + '<div class="sub">$' + usdt.toFixed(2) + '</div></div></div>';
            ["BTC","ETH","SOL","TRX","BNB"].forEach(k => {
              const qty = Number(h[k] || 0), usd = qty * Number(p[k] || 0);
              aHtml += '<div class="row"><div><div class="sym">' + k + '</div><div class="sub">Spot Asset</div></div><div class="val">' + qty.toFixed(k==="TRX"?2:4) + '<div class="sub">$' + usd.toFixed(2) + '</div></div></div>';
            });
            document.getElementById("homeAssets").innerHTML = aHtml;
            const hist = d.history || [];
            if (hist.length) {
              document.getElementById("histList").innerHTML = hist.map(i =>
                '<div class="row"><div><div class="sym">' + i.type + ' · ' + i.title + '</div><div class="sub">' + i.sub + '</div></div><div class="val sub">' + i.status + '</div></div>'
              ).join("");
            }
          })
          .catch(() => {
            document.getElementById("statusBadge").innerText = "Offline";
            document.getElementById("priveId").innerText = "ID: Retry";
            document.getElementById("homeAssets").innerHTML = '<p class="sub">Could not load assets. Reopen wallet.</p>';
          });
      </script>
    </body>
    </html>
    """, 200
@app.route("/health")
def health():
    return jsonify({"status": "ok", "db": "postgres" if USE_PG else "sqlite", "changenow": bool(CHANGENOW_API_KEY)}), 200


@app.route("/nowpayments/ipn", methods=["POST"])
def nowpayments_ipn():
    data = request.get_json(silent=True) or {}
    if NOWPAYMENTS_IPN_SECRET:
        sig = request.headers.get("x-nowpayments-sig", "")
        sorted_body = json.dumps(data, separators=(",", ":"), sort_keys=True)
        expected = hmac.new(NOWPAYMENTS_IPN_SECRET.encode("utf-8"), sorted_body.encode("utf-8"), hashlib.sha512).hexdigest()
        if not hmac.compare_digest(sig, expected):
            return jsonify({"ok": False, "error": "invalid signature"}), 403
    order_id = data.get("order_id", "")
    payment_id = str(data.get("payment_id", order_id))
    payment_status = data.get("payment_status", "")
    amount_usd = float(data.get("price_amount") or data.get("actually_paid") or 0)
    pay_curr = str(data.get("pay_currency", "")).upper()
    if payment_status in ("finished", "confirmed") and order_id.startswith("PRV-"):
        parts = order_id.split("-")
        if len(parts) >= 2 and parts[1].isdigit():
            tg_id = int(parts[1])
            already = db_exec("SELECT * FROM deposits WHERE order_id = %s", (payment_id,), fetch=True)
            if not already:
                db_exec("INSERT INTO deposits (order_id, telegram_id, amount_usd, status, pay_currency) VALUES (%s, %s, %s, 'paid', %s)", (payment_id, tg_id, amount_usd, pay_curr))
                db_exec("UPDATE users SET balance_usd = COALESCE(balance_usd, 0) + %s WHERE telegram_id = %s", (amount_usd, tg_id))
                u = get_user(tg_id) or {}
                send_msg(tg_id, f"◆ <b>Deposit Confirmed</b>\n\n▸ <b>Amount:</b> +${amount_usd:,.2f}\n▸ <b>Asset:</b> {pay_curr}\n▸ <b>Payment ID:</b> <code>{payment_id}</code>", kb_member())
                notify_admin(f"◆ <b>ADMIN ALERT · DEPOSIT</b>\n\n▸ <b>User:</b> <code>{u.get('prive_id', tg_id)}</code> (<code>{tg_id}</code>)\n▸ <b>Amount:</b> +${amount_usd:,.2f} ({pay_curr})\n▸ <b>Payment ID:</b> <code>{payment_id}</code>")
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
        msg = cb.get("message") or {}
        chat_id = (msg.get("chat") or {}).get("id")
        message_id = msg.get("message_id")
        tg_id = (cb.get("from") or {}).get("id")
        tg_post("answerCallbackQuery", {"callback_query_id": cb_id})
        if data == "wl:withdraw" and chat_id and message_id:
            edit_msg(chat_id, message_id, "◆ <b>Withdraw</b>\n\n▸ Payout integration coming next.", kb_wallet_inline())
        elif data == "dep:back" and chat_id and message_id:
            edit_msg(chat_id, message_id, "◆ <b>Deposit Funds</b>\n\nSelect a coin &amp; network to view your permanent deposit address:", kb_deposit_networks())
        elif data.startswith("net:") and chat_id and message_id and tg_id:
            coin_code = data.split(":")[1]
            coin_label = COINS.get(coin_code, coin_code.upper())
            address, err = get_or_create_permanent_address(tg_id, coin_code)
            if address:
                edit_msg(chat_id, message_id, f"◆ <b>{coin_label} Deposit Address</b>\n\n<b>Permanent Address (Tap to Copy):</b>\n<code>{address}</code>\n\n<blockquote>This is your personal permanent {coin_label} address. Send only <b>{coin_label}</b> on the matching network.</blockquote>", {"inline_keyboard": [[{"text": "← Back to Networks", "callback_data": "dep:back"}]]})
            else:
                edit_msg(chat_id, message_id, f"◆ <b>{coin_label} Unavailable</b>\n\n▸ {err}", {"inline_keyboard": [[{"text": "← Back to Networks", "callback_data": "dep:back"}]]})
        elif data == "sw:back" and chat_id and message_id and tg_id:
            clear_swap_session(tg_id)
            edit_msg(chat_id, message_id, "◆ <b>PRIVE Swap</b>\n\nSelect pair (USDT TRC20 → Crypto):", kb_swap_coins())
        elif data.startswith("sw:") and chat_id and message_id and tg_id:
            sym = data.split(":")[1]
            clear_swap_session(tg_id)
            user = get_user(tg_id)
            bal = float((user or {}).get("balance_usd") or 0.0)
            edit_msg(chat_id, message_id, f"◆ <b>Swap · USDT → {sym}</b>\n\n▸ <b>Available USDT:</b> ${bal:,.2f}\n\nSelect amount:", {"inline_keyboard": [[{"text": "$10", "callback_data": f"swgo:{sym}:10"}, {"text": "$25", "callback_data": f"swgo:{sym}:25"}], [{"text": "$50", "callback_data": f"swgo:{sym}:50"}, {"text": "$100", "callback_data": f"swgo:{sym}:100"}], [{"text": "← Back to Swap", "callback_data": "sw:back"}]]})
        elif data.startswith("swgo:") and chat_id and message_id and tg_id:
            _, sym, amt_str = data.split(":")
            usd_amt = float(amt_str)
            user = get_user(tg_id)
            bal = float((user or {}).get("balance_usd") or 0.0)
            if bal < usd_amt:
                edit_msg(chat_id, message_id, f"◆ <b>Insufficient Balance</b>\n\n▸ <b>Required:</b> ${usd_amt:,.2f} USDT\n▸ <b>Available:</b>${bal:,.2f} USDT", {"inline_keyboard": [[{"text": "Deposit", "callback_data": "dep:back"}, {"text": "← Back", "callback_data": "sw:back"}]]})
                return jsonify({"ok": True}), 200
            est, err = cn_estimate("USDT", sym, usd_amt)
            if err or not est:
                edit_msg(chat_id, message_id, f"◆ <b>Swap Unavailable</b>\n\n▸ {err or 'Try a higher amount.'}", {"inline_keyboard": [[{"text": "← Back to Swap", "callback_data": "sw:back"}]]})
            else:
                set_swap_session(tg_id, sym, usd_amt)
                edit_msg(chat_id, message_id, f"◆ <b>Swap · USDT → {sym}</b>\n\n▸ <b>Send:</b> {usd_amt:.2f} USDT (TRC20)\n▸ <b>Est. Receive:</b> ~{est:.6f} {sym}\n\n<i>Paste your {sym} receiving address to continue.</i>", {"inline_keyboard": [[{"text": "✕ Cancel", "callback_data": "sw:back"}]]})
        elif data.startswith("swst:") and chat_id and message_id:
            ex_id = data.split(":")[1]
            st, err = cn_get_status(ex_id)
            if err or not st:
                edit_msg(chat_id, message_id, f"◆ <b>Status Unavailable</b>\n\n▸ {err}", {"inline_keyboard": [[{"text": "← Back to Swap", "callback_data": "sw:back"}]]})
            else:
                status = st.get("status", "unknown").upper()
                payin = st.get("payinAddress", "")
                edit_msg(chat_id, message_id, f"◆ <b>Swap Status</b>\n\n▸ <b>Order ID:</b> <code>{ex_id}</code>\n▸ <b>Status:</b> <b>{status}</b>\n▸ <b>Send USDT (TRC20) To:</b>\n<code>{payin}</code>", {"inline_keyboard": [[{"text": "↻ Refresh Status", "callback_data": f"swst:{ex_id}"}], [{"text": "← Back to Swap", "callback_data": "sw:back"}]]})
        return jsonify({"ok": True}), 200
    msg = update.get("message") or {}
    chat_id = (msg.get("chat") or {}).get("id")
    text = (msg.get("text") or "").strip()
    tg_user = msg.get("from") or {}
    tg_id = tg_user.get("id")
    if not chat_id or not tg_id:
        return jsonify({"ok": True}), 200
    if text == "/admin" and tg_id == ADMIN_ID:
        u_cnt = (db_exec("SELECT COUNT(*) AS c FROM users", fetch=True) or {}).get("c", 0)
        d_sum = float((db_exec("SELECT COALESCE(SUM(amount_usd),0) AS s FROM deposits WHERE status='paid'", fetch=True) or {}).get("s", 0))
        s_cnt = (db_exec("SELECT COUNT(*) AS c FROM swaps", fetch=True) or {}).get("c", 0)
        recent = db_exec("SELECT prive_id, telegram_id, balance_usd FROM users ORDER BY created_at DESC LIMIT 5", fetchall=True) or []
        u_lines = "\n".join([f"▸ <code>{r['prive_id']}</code> · <code>{r['telegram_id']}</code> · ${float(r['balance_usd'] or 0):,.2f}" for r in recent]) or "▸ No users yet"
        send_msg(chat_id, f"◆ <b>PRIVE Admin Panel</b>\n\n▸ <b>Total Users:</b> {u_cnt}\n▸ <b>Total Deposits:</b> ${d_sum:,.2f}\n▸ <b>Total Swaps:</b> {s_cnt}\n▸ <b>Swap Engine:</b> {'Connected' if CHANGENOW_API_KEY else 'Missing'}\n\n<b>Recent Users:</b>\n{u_lines}\n\n<i>Manual Credit:</i> <code>/credit PRV-506707E6 100</code>", kb_member())
    elif text.startswith("/credit ") and tg_id == ADMIN_ID:
        parts = text.split()
        if len(parts) == 3:
            target = find_user_any(parts[1])
            try:
                amt = float(parts[2])
            except ValueError:
                amt = None
            if target and amt is not None:
                db_exec("UPDATE users SET balance_usd = COALESCE(balance_usd, 0) + %s WHERE telegram_id = %s", (amt, target["telegram_id"]))
                new_bal = float((get_user(target["telegram_id"]) or {}).get("balance_usd") or 0.0)
                send_msg(chat_id, f"◆ <b>Balance Credited</b>\n\n▸ <b>User:</b> <code>{target['prive_id']}</code>\n▸ <b>Added:</b> +${amt:,.2f}\n▸ <b>New USDT:</b>${new_bal:,.2f}", kb_member())
            else:
                send_msg(chat_id, "◆ User not found or invalid amount.", kb_member())
    elif text == "/start":
        clear_swap_session(tg_id)
        handle_start(chat_id, tg_id)
    elif text in ("Create ID", "Support", "Balance", "Account", "Deposit", "Swap", "Withdraw"):
        clear_swap_session(tg_id)
        if text == "Create ID":
            user, is_new = create_user(tg_id, tg_user.get("username"))
            if is_new:
                uname = f"@{tg_user.get('username')}" if tg_user.get("username") else "No username"
                notify_admin(f"◆ <b>ADMIN ALERT · NEW USER</b>\n\n▸ <b>PRIVE ID:</b> <code>{user['prive_id']}</code>\n▸ <b>TG ID:</b> <code>{tg_id}</code>\n▸ <b>Username:</b> {uname}")
            send_msg(chat_id, f"◆ <b>PRIVE ID Activated</b>\n\n<blockquote>Welcome to PRIVE. Your private account is ready.</blockquote>\n\n▸ <b>ID:</b> <code>{user['prive_id']}</code>\n▸ <b>Status:</b> Active\n▸ <b>KYC:</b> Not Started", kb_member())
        elif text == "Support":
            send_msg(chat_id, f"◆ <b>PRIVE Support</b>\n\n▸ Official Help: <a href=\"{SUPPORT_LINK}\">@privein</a>  ↗", kb_guest() if not get_user(tg_id) else kb_member())
        elif text == "Balance":
            user = get_user(tg_id)
            send_msg(chat_id, format_wallet_card(user), kb_wallet_inline()) if user else handle_start(chat_id, tg_id)
        elif text == "Account":
            user = get_user(tg_id)
            send_msg(chat_id, f"◆ <b>My Account</b>\n\n▸ <b>ID:</b> <code>{user['prive_id']}</code>\n▸ <b>Status:</b> {user['status'].title()}\n▸ <b>KYC:</b> {user['kyc_status']}", kb_member()) if user else handle_start(chat_id, tg_id)
        elif text == "Deposit":
            user = get_user(tg_id)
            send_msg(chat_id, "◆ <b>Deposit Funds</b>\n\nSelect a coin &amp; network to view your permanent deposit address:", kb_deposit_networks()) if user else handle_start(chat_id, tg_id)
        elif text == "Swap":
            user = get_user(tg_id)
            send_msg(chat_id, "◆ <b>PRIVE Swap</b>\n\nSelect pair (USDT TRC20 → Crypto):", kb_swap_coins()) if user else handle_start(chat_id, tg_id)
        elif text == "Withdraw":
            send_msg(chat_id, "◆ <b>Withdraw</b>\n\n▸ Coming next — payout integration pending.", kb_member())
    else:
        sess = get_swap_session(tg_id)
        if sess:
            to_coin = sess["to_coin"]
            usd_amt = float(sess["usd_amount"])
            if len(text) < 18 or " " in text:
                send_msg(chat_id, f"◆ <b>Invalid Address</b>\n\n▸ Please paste a valid <b>{to_coin}</b> receiving wallet address.", {"inline_keyboard": [[{"text": "✕ Cancel", "callback_data": "sw:back"}]]})
            else:
                clear_swap_session(tg_id)
                ex, err = cn_create_exchange("USDT", to_coin, usd_amt, text)
                if err or not ex:
                    send_msg(chat_id, f"◆ <b>Swap Creation Failed</b>\n\n▸ {err}", kb_member())
                else:
                    ex_id = ex["id"]
                    payin = ex["payinAddress"]
                    to_amt = ex.get("toAmount", "0")
                    send_msg(
                        chat_id,
                        f"◆ <b>PRIVE Swap Order Created</b>\n\n"
                        f"▸ <b>Order ID:</b> <code>{ex_id}</code>\n"
                        f"▸ <b>Send Exactly:</b> {usd_amt:.2f} USDT (TRC20)\n"
                        f"▸ <b>To Address (Tap to Copy):</b>\n<code>{payin}</code>\n\n"
                        f"▸ <b>Est. Receive:</b> ~{to_amt} {to_coin}\n"
                        f"▸ <b>Your Payout:</b> <code>{text}</code>\n\n"
                        f"<blockquote>Send real USDT (TRC20) above. Once confirmed on-chain, {to_coin} will be sent automatically to your wallet.</blockquote>",
                        {"inline_keyboard": [[{"text": "↻ Check Swap Status", "callback_data": f"swst:{ex_id}"}]]},
                    )
                    u = get_user(tg_id) or {}
                    notify_admin(f"◆ <b>ADMIN ALERT · REAL SWAP ORDER</b>\n\n▸ <b>User:</b> <code>{u.get('prive_id', tg_id)}</code>\n▸ <b>Order ID:</b> <code>{ex_id}</code>\n▸ <b>Pair:</b> {usd_amt:.2f} USDT → {to_coin}")
        else:
            send_msg(chat_id, "◆ Use the menu buttons below to navigate.", kb_member() if get_user(tg_id) else kb_guest())
