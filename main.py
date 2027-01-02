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


def get_spot_price(sym):
    try:
        r = requests.get(
            f"https://api.coinbase.com/v2/prices/{sym}-USD/spot",
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=6,
        )
        return float(r.json()["data"]["amount"])
    except Exception:
        return None


def get_live_prices_dict():
    out = {}
    for sym in SWAP_COINS:
        p = get_spot_price(sym)
        if p is not None:
            out[sym] = p
    return out


def cn_estimate(from_sym, to_sym, amount):
    if not CHANGENOW_API_KEY:
        return None, "CHANGENOW_API_KEY missing"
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
            timeout=10,
        )
        data = r.json()
        if "toAmount" in data:
            return float(data["toAmount"]), None
        return None, data.get("message", "Pair/amount unavailable")
    except Exception as e:
        return None, str(e)


def cn_create_exchange(from_sym, to_sym, amount, payout_address):
    if not CHANGENOW_API_KEY:
        return None, "CHANGENOW_API_KEY missing"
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
            timeout=15,
        )
        data = r.json()
        if data.get("id") and data.get("payinAddress"):
            return data, None
        return None, data.get("message", "Failed to create real exchange")
    except Exception as e:
        return None, str(e)


def cn_get_status(exchange_id):
    if not CHANGENOW_API_KEY:
        return None, "CHANGENOW_API_KEY missing"
    try:
        r = requests.get(
            "https://api.changenow.io/v2/exchange/by-id",
            headers={"x-changenow-api-key": CHANGENOW_API_KEY},
            params={"id": exchange_id},
            timeout=10,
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
        return None, "NOWPAYMENTS_API_KEY missing"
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
            timeout=15,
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
        return requests.post(f"https://api.telegram.org/bot{BOT_TOKEN}/{method}", json=payload, timeout=30).json()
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
                    timeout=30,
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
        return jsonify({"ok": False, "balance_usd": 0.0, "usdt_balance": 0.0, "prive_id": "Open inside Telegram", "holdings": {}, "prices": prices})
    user = get_user(int(tg_id_str))
    if not user:
        return jsonify({"ok": False, "balance_usd": 0.0, "usdt_balance": 0.0, "prive_id": "Not Registered", "holdings": {}, "prices": prices})
    usdt = float(user.get("balance_usd") or 0.0)
    h = get_user_holdings(int(tg_id_str))
    total_usd = usdt + sum(h[sym] * prices.get(sym, 0.0) for sym in SWAP_COINS)
    return jsonify({
        "ok": True,
        "prive_id": user["prive_id"],
        "balance_usd": total_usd,
        "usdt_balance": usdt,
        "holdings": h,
        "prices": prices,
    })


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
        * { box-sizing:border-box; }
        body { background:#090b0e; color:#f5f6f8; font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif; margin:0; padding:16px 16px 32px; }
        .top { display:flex; justify-content:space-between; align-items:center; margin-bottom:14px; }
        .brand { font-size:16px; font-weight:700; letter-spacing:2px; }
        .pill { font-size:11px; color:#d1d5db; background:#141820; border:1px solid #262c38; border-radius:999px; padding:5px 11px; }
        .hero { background:linear-gradient(145deg,#171b24 0%,#0f1218 100%); border:1px solid #262d3a; border-radius:20px; padding:20px; margin-bottom:14px; }
        .lbl { color:#8a93a3; font-size:12px; letter-spacing:.4px; margin:0; }
        .bal { font-size:38px; font-weight:700; margin:10px 0 6px; letter-spacing:-.5px; }
        .idline { color:#9ca6b7; font-size:12px; margin:0; }
        .actions { display:grid; grid-template-columns:repeat(3,1fr); gap:10px; margin-top:18px; }
        .btn { background:#f5f6f8; color:#090b0e; border:none; border-radius:12px; padding:11px 6px; font-size:13px; font-weight:600; cursor:pointer; text-align:center; }
        .btn.dark { background:#181d26; color:#f5f6f8; border:1px solid #2a313f; }
        .card { background:#11151c; border:1px solid #202632; border-radius:18px; padding:16px; margin-bottom:14px; }
        .ctitle { font-size:13px; font-weight:600; color:#cfd5df; margin:0 0 10px; letter-spacing:.3px; }
        .item { display:flex; justify-content:space-between; align-items:center; padding:10px 0; border-bottom:1px solid #1b202b; }
        .item:last-child { border-bottom:none; padding-bottom:2px; }
        .sym { font-weight:600; font-size:14px; }
        .sub { color:#7f8899; font-size:11px; margin-top:2px; }
        .val { text-align:right; font-size:14px; font-weight:600; }
        .muted { color:#8a93a3; font-size:12px; font-weight:400; margin-top:2px; }
      </style>
    </head>
    <body>
      <div class="top">
        <div class="brand">◆ PRIVE</div>
        <div class="pill" id="statusBadge">Connecting</div>
      </div>

      <div class="hero">
        <p class="lbl">Total Portfolio Value</p>
        <p class="bal" id="balance">$0.00</p>
        <p class="idline" id="priveId">ID: Loading...</p>
        <div class="actions">
          <button class="btn" onclick="closeTip('Deposit')">Deposit</button>
          <button class="btn dark" onclick="closeTip('Swap')">Swap</button>
          <button class="btn dark" onclick="closeTip('Support')">Support</button>
        </div>
      </div>

      <div class="card">
        <p class="ctitle">Your Assets</p>
        <div id="assets"><p class="sub">Loading balances...</p></div>
      </div>

      <div class="card">
        <p class="ctitle">Live Market Rates</p>
        <div id="rates"><p class="sub">Fetching live rates...</p></div>
      </div>

      <script>
        const tg = window.Telegram && window.Telegram.WebApp;
        if (tg) { tg.ready(); tg.expand(); }
        function closeTip(action) {
          if (tg) { tg.showAlert("Use '" + action + "' button inside the PRIVE bot chat."); }
        }
        const tgId = (tg && tg.initDataUnsafe && tg.initDataUnsafe.user && tg.initDataUnsafe.user.id) || "";
        fetch("/api/me?tg_id=" + encodeURIComponent(tgId))
          .then(r => r.json())
          .then(d => {
            document.getElementById("priveId").innerText = "ID: " + (d.prive_id || "Guest");
            document.getElementById("balance").innerText = "$" + Number(d.balance_usd || 0).toLocaleString(undefined,{minimumFractionDigits:2,maximumFractionDigits:2});
            document.getElementById("statusBadge").innerText = d.ok ? "● Live" : "Guest";

            const p = d.prices || {};
            const h = d.holdings || {};
            const assetsEl = document.getElementById("assets");
            const usdt = Number(d.usdt_balance || 0);
            let aHtml = '<div class="item"><div><div class="sym">USDT</div><div class="sub">Tether USD</div></div><div class="val">' + usdt.toFixed(2) + '<div class="muted">$' + usdt.toFixed(2) + '</div></div></div>';
            ["BTC","ETH","SOL","TRX","BNB"].forEach(k => {
              const qty = Number(h[k] || 0);
              const usd = qty * Number(p[k] || 0);
              aHtml += '<div class="item"><div><div class="sym">' + k + '</div><div class="sub">Spot Asset</div></div><div class="val">' + qty.toFixed(k==="TRX"?2:4) + '<div class="muted">$' + usd.toFixed(2) + '</div></div></div>';
            });
            assetsEl.innerHTML = aHtml;

            const ratesEl = document.getElementById("rates");
            const keys = Object.keys(p);
            if (!keys.length) {
              ratesEl.innerHTML = '<p class="sub">No rates right now.</p>';
              return;
            }
            let rHtml = "";
            keys.forEach(k => {
              const val = Number(p[k]);
              const fmt = val >= 100 ? val.toLocaleString(undefined,{minimumFractionDigits:2,maximumFractionDigits:2}) : val.toFixed(4);
              rHtml += '<div class="item"><div class="sym">' + k + '</div><div class="val">$' + fmt + '</div></div>';
            });
            ratesEl.innerHTML = rHtml;
          })
          .catch(() => {
            document.getElementById("statusBadge").innerText = "Offline";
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
            edit_msg(chat_id, message_id, "◆ <b>Real On-Chain Swap (ChangeNOW)</b>\n\nSelect pair (USDT TRC20 → Crypto):", kb_swap_coins())
        elif data.startswith("sw:") and chat_id and message_id and tg_id:
            sym = data.split(":")[1]
            clear_swap_session(tg_id)
            edit_msg(chat_id, message_id, f"◆ <b>Real Swap: USDT (TRC20) → {sym}</b>\n\nSelect USDT amount to swap on-chain:", {"inline_keyboard": [[{"text": "$10", "callback_data": f"swgo:{sym}:10"}, {"text": "$25", "callback_data": f"swgo:{sym}:25"}], [{"text": "$50", "callback_data": f"swgo:{sym}:50"}, {"text": "$100", "callback_data": f"swgo:{sym}:100"}], [{"text": "← Back to Swap", "callback_data": "sw:back"}]]})
        elif data.startswith("swgo:") and chat_id and message_id and tg_id:
            _, sym, amt_str = data.split(":")
            usd_amt = float(amt_str)
            est, err = cn_estimate("USDT", sym, usd_amt)
            if err or not est:
                edit_msg(chat_id, message_id, f"◆ <b>ChangeNOW Estimate Error</b>\n\n▸ {err or 'Try a higher amount.'}", {"inline_keyboard": [[{"text": "← Back to Swap", "callback_data": "sw:back"}]]})
            else:
                set_swap_session(tg_id, sym, usd_amt)
                edit_msg(chat_id, message_id, f"◆ <b>Real Swap Quote</b>\n\n▸ <b>Send:</b> {usd_amt:.2f} USDT (TRC20)\n▸ <b>Est. Receive:</b> ~{est:.6f} {sym}\n\n<blockquote>Reply to this chat with your <b>real {sym} receiving wallet address</b> to generate your ChangeNOW deposit address.</blockquote>", {"inline_keyboard": [[{"text": "✕ Cancel", "callback_data": "sw:back"}]]})
        elif data.startswith("swst:") and chat_id and message_id:
            ex_id = data.split(":")[1]
            st, err = cn_get_status(ex_id)
            if err or not st:
                edit_msg(chat_id, message_id, f"◆ <b>Status Unavailable</b>\n\n▸ {err}", {"inline_keyboard": [[{"text": "← Back to Swap", "callback_data": "sw:back"}]]})
            else:
                status = st.get("status", "unknown").upper()
                payin = st.get("payinAddress", "")
                edit_msg(chat_id, message_id, f"◆ <b>ChangeNOW Swap Status</b>\n\n▸ <b>Order ID:</b> <code>{ex_id}</code>\n▸ <b>Status:</b> <b>{status}</b>\n▸ <b>Send USDT (TRC20) To:</b>\n<code>{payin}</code>", {"inline_keyboard": [[{"text": "↻ Refresh Status", "callback_data": f"swst:{ex_id}"}], [{"text": "← Back to Swap", "callback_data": "sw:back"}]]})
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
        send_msg(chat_id, f"◆ <b>PRIVE Admin Panel</b>\n\n▸ <b>Total Users:</b> {u_cnt}\n▸ <b>Total Deposits:</b> ${d_sum:,.2f}\n▸ <b>Total Swaps:</b> {s_cnt}\n▸ <b>ChangeNOW API:</b> {'Connected' if CHANGENOW_API_KEY else 'Missing'}\n\n<b>Recent Users:</b>\n{u_lines}\n\n<i>Manual Credit:</i> <code>/credit PRV-506707E6 100</code>", kb_member())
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
                send_msg(chat_id, f"◆ <b>Balance Credited</b>\n\n▸ <b>User:</b> <code>{target['prive_id']}</code>\n▸ <b>Added:</b> +${amt:,.2f}\n▸ <b>New USDT:</b> ${new_bal:,.2f}", kb_member())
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
            send_msg(chat_id, "◆ <b>Real On-Chain Swap (ChangeNOW)</b>\n\nSelect pair (USDT TRC20 → Crypto):", kb_swap_coins()) if user else handle_start(chat_id, tg_id)
        elif text == "Withdraw":
            send_msg(chat_id, "◆ <b>Withdraw</b>\n\n▸ Coming next — payout integration pending.", kb_member())
    else:
        sess = get_swap_session(tg_id)
        if sess and len(text) >= 18 and " " not in text:
            to_coin = sess["to_coin"]
            usd_amt = float(sess["usd_amount"])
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
                    f"◆ <b>Real ChangeNOW Order Created</b>\n\n"
                    f"▸ <b>Order ID:</b> <code>{ex_id}</code>\n"
                    f"▸ <b>Send Exactly:</b> {usd_amt:.2f} USDT (TRC20)\n"
                    f"▸ <b>To Address (Tap to Copy):</b>\n<code>{payin}</code>\n\n"
                    f"▸ <b>Est. Receive:</b> ~{to_amt} {to_coin}\n"
                    f"▸ <b>Your Payout:</b> <code>{text}</code>\n\n"
                    f"<blockquote>Send real USDT (TRC20) above. Once confirmed on-chain, ChangeNOW automatically sends {to_coin} to your wallet.</blockquote>",
                    {"inline_keyboard": [[{"text": "↻ Check Swap Status", "callback_data": f"swst:{ex_id}"}]]},
                )
                u = get_user(tg_id) or {}
                notify_admin(f"◆ <b>ADMIN ALERT · REAL SWAP ORDER</b>\n\n▸ <b>User:</b> <code>{u.get('prive_id', tg_id)}</code>\n▸ <b>Order ID:</b> <code>{ex_id}</code>\n▸ <b>Pair:</b> {usd_amt:.2f} USDT → {to_coin}")
        else:
            handle_start(chat_id, tg_id)
    return jsonify({"ok": True}), 200


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
