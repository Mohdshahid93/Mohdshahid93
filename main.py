import os
import json
import sqlite3
import secrets
import hashlib
from datetime import datetime
import requests
from flask import Flask, request, jsonify, render_template_string

BOT_TOKEN = os.environ.get("BOT_TOKEN", "").strip()
APP_URL = os.environ.get("APP_URL", "https://mohdshahid93-1.onrender.com").strip().rstrip("/")
WEBHOOK_SECRET = os.environ.get("WEBHOOK_SECRET", "PRIVE_Wallet_2027_Secure_91xK7p").strip()
DB_PATH = os.environ.get("DB_PATH", "prive_wallet.db")
SUPPORT_USERNAME = "@privein"
BANNER_FILENAME = "banner.png"

SUPPORTED_ASSETS = [
    {"symbol": "USDT", "name": "Tether USD", "networks": ["TRC20", "BEP20", "ERC20", "Polygon"], "price_usd": 1.0},
    {"symbol": "USDC", "name": "USD Coin", "networks": ["ERC20", "BEP20", "Polygon"], "price_usd": 1.0},
    {"symbol": "BTC",  "name": "Bitcoin", "networks": ["BTC"], "price_usd": 0.0},
    {"symbol": "ETH",  "name": "Ethereum", "networks": ["ERC20"], "price_usd": 0.0},
    {"symbol": "SOL",  "name": "Solana", "networks": ["SOL"], "price_usd": 0.0},
    {"symbol": "TRX",  "name": "TRON", "networks": ["TRC20"], "price_usd": 0.0},
    {"symbol": "BNB",  "name": "BNB", "networks": ["BEP20"], "price_usd": 0.0},
]

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
app = Flask(__name__, static_folder=os.path.join(BASE_DIR, "static"), static_url_path="/static")

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db()
    cur = conn.cursor()
    cur.executescript("""
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        telegram_id INTEGER UNIQUE NOT NULL,
        username TEXT, first_name TEXT,
        prive_id TEXT UNIQUE,
        status TEXT DEFAULT 'active',
        kyc_status TEXT DEFAULT 'Not Started',
        security_ref TEXT,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    );
    CREATE TABLE IF NOT EXISTS wallet_balances (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        prive_id TEXT NOT NULL, asset TEXT NOT NULL,
        available REAL DEFAULT 0.0, locked REAL DEFAULT 0.0, pending REAL DEFAULT 0.0,
        UNIQUE(prive_id, asset)
    );
    CREATE TABLE IF NOT EXISTS deposit_addresses (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        prive_id TEXT NOT NULL, asset TEXT NOT NULL, network TEXT NOT NULL,
        address TEXT NOT NULL, status TEXT DEFAULT 'Active',
        created_at TEXT DEFAULT CURRENT_TIMESTAMP,
        UNIQUE(prive_id, asset, network)
    );
    CREATE TABLE IF NOT EXISTS user_settings (
        prive_id TEXT PRIMARY KEY,
        notifications INTEGER DEFAULT 1, language TEXT DEFAULT 'English',
        appearance TEXT DEFAULT 'Dark', currency TEXT DEFAULT 'USD',
        privacy_hide_balance INTEGER DEFAULT 0
    );
    CREATE TABLE IF NOT EXISTS active_sessions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        prive_id TEXT NOT NULL, device TEXT NOT NULL,
        platform TEXT DEFAULT 'Telegram', status TEXT DEFAULT 'Active',
        last_active TEXT DEFAULT CURRENT_TIMESTAMP
    );
    CREATE TABLE IF NOT EXISTS security_events (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        telegram_id INTEGER, prive_id TEXT,
        event_type TEXT NOT NULL, details TEXT,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    );
    CREATE TABLE IF NOT EXISTS support_tickets (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        ticket_id TEXT UNIQUE NOT NULL, telegram_id INTEGER NOT NULL,
        prive_id TEXT, category TEXT NOT NULL, status TEXT DEFAULT 'Open',
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    );
    CREATE TABLE IF NOT EXISTS mini_apps (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        code TEXT UNIQUE NOT NULL, name TEXT NOT NULL,
        description TEXT, status TEXT DEFAULT 'coming_soon', url TEXT
    );
    """)
    for code, name, desc, status, url in [
        ("prive_wallet", "💼 PRIVE Wallet", "Manage your digital assets.", "active", APP_URL),
        ("prive_mart", "🛍️ PRIVE Mart", "Coming Soon", "coming_soon", ""),
        ("prive_play", "🎮 PRIVE Play", "Coming Soon", "coming_soon", ""),
    ]:
        cur.execute(
            "INSERT OR IGNORE INTO mini_apps (code, name, description, status, url) VALUES (?, ?, ?, ?, ?)",
            (code, name, desc, status, url),
        )
    conn.commit()
    conn.close()

init_db()

def tg_api(method, payload):
    if not BOT_TOKEN:
        return {}
    try:
        r = requests.post(f"https://api.telegram.org/bot{BOT_TOKEN}/{method}", json=payload, timeout=30)
        return r.json()
    except Exception as e:
        print(f"TG API Error ({method}):", e)
        return {}

def send_message(chat_id, text, reply_markup=None, parse_mode="HTML"):
    payload = {"chat_id": chat_id, "text": text, "parse_mode": parse_mode, "disable_web_page_preview": True}
    if reply_markup:
        payload["reply_markup"] = reply_markup
    return tg_api("sendMessage", payload)

def send_photo(chat_id, photo_url, caption, reply_markup=None, parse_mode="HTML"):
    if not BOT_TOKEN:
        return {}
    local_path = os.path.join(BASE_DIR, "static", BANNER_FILENAME)
    data = {"chat_id": chat_id, "caption": caption, "parse_mode": parse_mode}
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
        print("TG sendPhoto local error:", e)
    payload = {"chat_id": chat_id, "photo": photo_url, "caption": caption, "parse_mode": parse_mode}
    if reply_markup:
        payload["reply_markup"] = reply_markup
    return tg_api("sendPhoto", payload)

def answer_callback(callback_id, text="", show_alert=False):
    tg_api("answerCallbackQuery", {"callback_query_id": callback_id, "text": text, "show_alert": show_alert})

def gen_ref(prefix):
    return f"{prefix}-{secrets.token_hex(4).upper()}"

def get_user(telegram_id):
    conn = get_db()
    row = conn.execute("SELECT * FROM users WHERE telegram_id = ?", (telegram_id,)).fetchone()
    conn.close()
    return row

def log_security_event(telegram_id, prive_id, event_type, details=""):
    conn = get_db()
    conn.execute(
        "INSERT INTO security_events (telegram_id, prive_id, event_type, details) VALUES (?, ?, ?, ?)",
        (telegram_id, prive_id, event_type, details),
    )
    conn.commit()
    conn.close()

def create_prive_id(telegram_id, username, first_name):
    conn = get_db()
    existing = conn.execute("SELECT * FROM users WHERE telegram_id = ?", (telegram_id,)).fetchone()
    if existing:
        conn.close()
        return existing
    prive_id = gen_ref("PRV")
    conn.execute(
        "INSERT INTO users (telegram_id, username, first_name, prive_id, status, kyc_status) VALUES (?, ?, ?, ?, 'active', 'Not Started')",
        (telegram_id, username or "", first_name or "", prive_id),
    )
    for asset in SUPPORTED_ASSETS:
        conn.execute(
            "INSERT OR IGNORE INTO wallet_balances (prive_id, asset, available, locked, pending) VALUES (?, ?, 0.0, 0.0, 0.0)",
            (prive_id, asset["symbol"]),
        )
    conn.execute("INSERT OR IGNORE INTO user_settings (prive_id) VALUES (?)", (prive_id,))
    conn.execute(
        "INSERT INTO active_sessions (prive_id, device, platform, status) VALUES (?, 'Telegram Mobile', 'Telegram', 'Active')",
        (prive_id,),
    )
    conn.commit()
    user = conn.execute("SELECT * FROM users WHERE telegram_id = ?", (telegram_id,)).fetchone()
    conn.close()
    log_security_event(telegram_id, prive_id, "PRIVE_ID_CREATED", "Account created")
    return user

def get_balances(prive_id):
    conn = get_db()
    rows = conn.execute("SELECT asset, available, locked, pending FROM wallet_balances WHERE prive_id = ?", (prive_id,)).fetchall()
    conn.close()
    data = {a["symbol"]: {"available": 0.0, "locked": 0.0, "pending": 0.0} for a in SUPPORTED_ASSETS}
    for r in rows:
        data[r["asset"]] = {"available": r["available"], "locked": r["locked"], "pending": r["pending"]}
    return data

def get_total_usd(balances):
    return sum(balances.get(a["symbol"], {}).get("available", 0.0) * a["price_usd"] for a in SUPPORTED_ASSETS)

def get_or_create_deposit_address(prive_id, asset, network):
    conn = get_db()
    row = conn.execute(
        "SELECT address FROM deposit_addresses WHERE prive_id = ? AND asset = ? AND network = ?",
        (prive_id, asset, network),
    ).fetchone()
    if row:
        conn.close()
        return row["address"]
    digest = hashlib.sha256(f"{prive_id}:{asset}:{network}".encode()).hexdigest()[:24]
    addr = f"T{digest[:10]}...{digest[-6:]}" if network == "TRC20" else f"0x{digest[:8]}...{digest[-6:]}"
    conn.execute(
        "INSERT INTO deposit_addresses (prive_id, asset, network, address, status) VALUES (?, ?, ?, ?, 'Active')",
        (prive_id, asset, network, addr),
    )
    conn.commit()
    conn.close()
    return addr
def kb_guest_welcome():
    return {
        "inline_keyboard": [
            [{"text": "◆  Open Wallet", "web_app": {"url": APP_URL}}],
            [{"text": "◇  Create PRIVE ID", "callback_data": "create_id"}],
        ]
    }

def kb_returning_welcome():
    return {
        "inline_keyboard": [
            [{"text": "◆  Open Wallet", "web_app": {"url": APP_URL}}],
            [{"text": "▸  Balance", "callback_data": "view_all_assets"}, {"text": "▸  Account", "callback_data": "open_account"}],
        ]
    }

def kb_guest_required():
    return {"inline_keyboard": [[{"text": "🆔 Create PRIVE ID", "callback_data": "create_id"}], [{"text": "💼 Open Wallet", "web_app": {"url": APP_URL}}]]}

def kb_restricted():
    return {"inline_keyboard": [[{"text": "🎧 Contact Support", "url": "https://t.me/privein"}]]}

def kb_open_wallet():
    return {"inline_keyboard": [[{"text": "💼 Open Wallet", "web_app": {"url": APP_URL}}]]}

def check_access(chat_id, telegram_id, require_id=True):
    user = get_user(telegram_id)
    if user and user["status"] == "blacklisted":
        sec_ref = user["security_ref"] or gen_ref("PRV-SEC")
        send_message(chat_id, f"🚫 <b>ACCESS RESTRICTED</b>\n\nReference: <code>{sec_ref}</code>", kb_restricted())
        return None, "blacklisted"
    if require_id and not user:
        send_message(chat_id, "🔐 <b>PRIVE ID REQUIRED</b>\n\nCreate your PRIVE ID to continue.", kb_guest_required())
        return None, "guest"
    return user, "active" if user else "guest"

def handle_start(chat_id, tg_user):
    user = get_user(tg_user["id"])
    if user and user["status"] == "blacklisted":
        check_access(chat_id, tg_user["id"], require_id=True)
        return
    banner_url = f"{APP_URL}/static/{BANNER_FILENAME}"
    if not user:
        caption = (
            "👋 <b>Welcome to PRIVE!</b>\n"
            "Your private all-in-one digital ecosystem.\n"
            "Hold, send, receive and swap USDT, BTC, ETH, SOL and more, and deal with a middleman on your side.\n\n"
            "✨ <b>What you can do with PRIVE:</b>\n"
            "Wallet | Send &amp; Receive | Swap | P2P\n"
            "Secure Escrow | Middleman Service\n"
            "Verified Groups | Brand Partnerships\n"
            "Mini Apps (future tools)\n\n"
            "🤝 <b>For Group Admins:</b>\n"
            "Partner with PRIVE for middleman support and help keep your members' deals safer.\n\n"
            "<b>More About Us:</b>\n"
            "🔗 <a href=\"https://t.me/privenotices\">News</a> | "
            "<a href=\"https://t.me/privehq\">Community</a> | "
            "<a href=\"https://t.me/prive_network\">Channel</a>\n\n"
            "⬇️ Open your PRIVE Wallet below!"
        )
        res = send_photo(chat_id, banner_url, caption, kb_guest_welcome())
        if not res.get("ok"):
            send_message(chat_id, caption, kb_guest_welcome())
    else:
        total_usd = get_total_usd(get_balances(user["prive_id"]))
        caption = (
            "<b>P R I V E</b>  ·  <code>WALLET</code>\n\n"
            f"Balance: <b>$ {total_usd:,.2f}</b>\n"
            f"ID: <code>{user['prive_id']}</code>"
        )
        res = send_photo(chat_id, banner_url, caption, kb_returning_welcome())
        if not res.get("ok"):
            send_message(chat_id, caption, kb_returning_welcome())

def handle_balance(chat_id, tg_id):
    user, state = check_access(chat_id, tg_id, require_id=True)
    if state != "active":
        return
    b = get_balances(user["prive_id"])
    total_usd = get_total_usd(b)
    text = (
        f"💼 <b>YOUR PRIVE BALANCE</b>\n\n<b>$ {total_usd:,.2f}</b>\n"
        f"💵 USDT — {b['USDT']['available']:,.2f}\n"
        f"🪙 BTC — {b['BTC']['available']:.4f}\n"
        f"🔷 ETH — {b['ETH']['available']:.4f}"
    )
    send_message(chat_id, text, {"inline_keyboard": [[{"text": "📊 All Assets", "callback_data": "view_all_assets"}], [{"text": "💼 Open Wallet", "web_app": {"url": APP_URL}}]]})

def handle_assets(chat_id):
    lines = ["📊 <b>SUPPORTED ASSETS</b>\n"]
    for a in SUPPORTED_ASSETS:
        lines.append(f"• <b>{a['symbol']}</b> ({a['name']}) — {', '.join(a['networks'])}")
    send_message(chat_id, "\n".join(lines), kb_open_wallet())

def handle_deposit(chat_id, tg_id):
    user, state = check_access(chat_id, tg_id, require_id=True)
    if state != "active":
        return
    kb = {"inline_keyboard": [
        [{"text": "₮ USDT", "callback_data": "dep_asset:USDT"}, {"text": "USDC", "callback_data": "dep_asset:USDC"}],
        [{"text": "₿ BTC", "callback_data": "dep_asset:BTC"}, {"text": "Ξ ETH", "callback_data": "dep_asset:ETH"}],
        [{"text": "◎ SOL", "callback_data": "dep_asset:SOL"}, {"text": "TRX", "callback_data": "dep_asset:TRX"}],
        [{"text": "💼 Open Wallet", "web_app": {"url": APP_URL}}],
    ]}
    send_message(chat_id, "💳 <b>PRIVE DEPOSIT</b>\n\nSelect an asset.", kb)

def handle_withdraw(chat_id, tg_id):
    user, state = check_access(chat_id, tg_id, require_id=True)
    if state != "active":
        return
    if user["kyc_status"] != "Approved":
        send_message(chat_id, f"🔐 <b>VERIFICATION REQUIRED</b>\n\nKYC status: <b>{user['kyc_status']}</b>", kb_open_wallet())
        return
    send_message(chat_id, "💸 <b>WITHDRAW FUNDS</b>\n\nOpen Wallet to continue.", kb_open_wallet())

def handle_account(chat_id, tg_id):
    user, state = check_access(chat_id, tg_id, require_id=True)
    if state != "active":
        return
    uname = f"@{user['username']}" if user["username"] else "Not set"
    text = f"👤 <b>MY PRIVE ACCOUNT</b>\n\nID: <code>{user['prive_id']}</code>\nUsername: {uname}\nStatus: <b>{user['status'].title()}</b>\nKYC: <b>{user['kyc_status']}</b>"
    send_message(chat_id, text, {"inline_keyboard": [[{"text": "🛡️ Security", "callback_data": "open_security"}, {"text": "📱 Sessions", "callback_data": "open_sessions"}], [{"text": "💼 Open Wallet", "web_app": {"url": APP_URL}}]]})

def handle_security(chat_id, tg_id):
    user, state = check_access(chat_id, tg_id, require_id=True)
    if state != "active":
        return
    send_message(chat_id, "🛡️ <b>SECURITY CENTER</b>\n\nAccount Protection: <b>Active</b>", {"inline_keyboard": [[{"text": "📱 Active Sessions", "callback_data": "open_sessions"}], [{"text": "⬅️ Back", "callback_data": "open_account"}]]})

def handle_sessions(chat_id, tg_id):
    user, state = check_access(chat_id, tg_id, require_id=True)
    if state != "active":
        return
    conn = get_db()
    rows = conn.execute("SELECT device, platform, status, last_active FROM active_sessions WHERE prive_id = ?", (user["prive_id"],)).fetchall()
    conn.close()
    lines = ["📱 <b>ACTIVE SESSIONS</b>\n"] + [f"• <b>{r['device']}</b> ({r['platform']}) — {r['status']}" for r in rows]
    send_message(chat_id, "\n".join(lines), kb_open_wallet())

def handle_apps(chat_id):
    conn = get_db()
    apps_list = conn.execute("SELECT name, description, status, url FROM mini_apps ORDER BY id ASC").fetchall()
    conn.close()
    buttons = [[{"text": a["name"], "web_app": {"url": a["url"]}}] if a["status"] == "active" and a["url"] else [{"text": f"{a['name']} (Soon)", "callback_data": "app_coming_soon"}] for a in apps_list]
    send_message(chat_id, "✨ <b>PRIVE MINI APPS</b>", {"inline_keyboard": buttons})

def handle_settings(chat_id, tg_id):
    user, state = check_access(chat_id, tg_id, require_id=True)
    if state != "active":
        return
    conn = get_db()
    s = conn.execute("SELECT * FROM user_settings WHERE prive_id = ?", (user["prive_id"],)).fetchone()
    conn.close()
    kb = {"inline_keyboard": [
        [{"text": f"🔔 Notifications: {'ON' if s['notifications'] else 'OFF'}", "callback_data": "set_toggle_notif"}],
        [{"text": f"🎨 Appearance: {s['appearance']}", "callback_data": "set_toggle_theme"}],
        [{"text": f"🔐 Hide Balance: {'ON' if s['privacy_hide_balance'] else 'OFF'}", "callback_data": "set_toggle_privacy"}],
        [{"text": "💼 Open Wallet", "web_app": {"url": APP_URL}}],
    ]}
    send_message(chat_id, "⚙️ <b>ACCOUNT SETTINGS</b>", kb)

def handle_support(chat_id):
    kb = {"inline_keyboard": [
        [{"text": "👤 Account & PRIVE ID", "callback_data": "sup_cat:Account & PRIVE ID"}],
        [{"text": "💰 Deposit / Withdrawal", "callback_data": "sup_cat:Deposit / Withdrawal"}],
        [{"text": "🎫 My Tickets", "callback_data": "sup_my_tickets"}],
        [{"text": "🎧 Contact @privein", "url": "https://t.me/privein"}],
    ]}
    send_message(chat_id, "🎧 <b>PRIVE SUPPORT CENTER</b>", kb)

def handle_callback(cb):
    cb_id = cb["id"]
    data = cb.get("data", "")
    tg_user = cb["from"]
    chat_id = cb["message"]["chat"]["id"]

    if data == "create_id":
        user = create_prive_id(tg_user["id"], tg_user.get("username"), tg_user.get("first_name"))
        answer_callback(cb_id, "PRIVE ID ready!")
        send_message(chat_id, f"✅ <b>PRIVE ID CREATED</b>\n\nID: <code>{user['prive_id']}</code>\nStatus: <b>Active</b>", kb_open_wallet())
    elif data == "view_all_assets":
        answer_callback(cb_id)
        handle_assets(chat_id)
    elif data == "open_account":
        answer_callback(cb_id)
        handle_account(chat_id, tg_user["id"])
    elif data == "open_security":
        answer_callback(cb_id)
        handle_security(chat_id, tg_user["id"])
    elif data == "open_sessions":
        answer_callback(cb_id)
        handle_sessions(chat_id, tg_user["id"])
    elif data == "app_coming_soon":
        answer_callback(cb_id, "Coming soon!", show_alert=True)
    elif data.startswith("dep_asset:"):
        asset = data.split(":", 1)[1]
        user, state = check_access(chat_id, tg_user["id"], require_id=True)
        answer_callback(cb_id)
        if state == "active":
            nets = next((a["networks"] for a in SUPPORTED_ASSETS if a["symbol"] == asset), ["TRC20"])
            btns = [[{"text": f"{asset} ({n})", "callback_data": f"dep_net:{asset}:{n}"}] for n in nets]
            send_message(chat_id, f"💳 <b>SELECT NETWORK FOR {asset}</b>", {"inline_keyboard": btns})
    elif data.startswith("dep_net:"):
        _, asset, net = data.split(":", 2)
        user, state = check_access(chat_id, tg_user["id"], require_id=True)
        answer_callback(cb_id)
        if state == "active":
            addr = get_or_create_deposit_address(user["prive_id"], asset, net)
            send_message(chat_id, f"💳 <b>{asset} ({net})</b>\n\n<code>{addr}</code>", kb_open_wallet())
    elif data.startswith("sup_cat:"):
        cat = data.split(":", 1)[1]
        user = get_user(tg_user["id"])
        tid = gen_ref("TKT")
        conn = get_db()
        conn.execute(
            "INSERT INTO support_tickets (ticket_id, telegram_id, prive_id, category, status) VALUES (?, ?, ?, ?, 'Open')",
            (tid, tg_user["id"], user["prive_id"] if user else None, cat),
        )
        conn.commit()
        conn.close()
        answer_callback(cb_id, "Ticket created!")
        send_message(chat_id, f"🎫 <b>TICKET CREATED</b>\nID: <code>{tid}</code>\nCategory: {cat}\nSupport: {SUPPORT_USERNAME}", kb_restricted())
    elif data == "sup_my_tickets":
        conn = get_db()
        rows = conn.execute(
            "SELECT ticket_id, category, status FROM support_tickets WHERE telegram_id = ? ORDER BY id DESC LIMIT 10",
            (tg_user["id"],),
        ).fetchall()
        conn.close()
        lines = ["🎫 <b>MY TICKETS</b>\n"] + ([f"• <code>{r['ticket_id']}</code> — {r['category']} ({r['status']})" for r in rows] or ["No tickets yet."])
        answer_callback(cb_id)
        send_message(chat_id, "\n".join(lines), kb_restricted())
    elif data in ("set_toggle_notif", "set_toggle_theme", "set_toggle_privacy"):
        user, state = check_access(chat_id, tg_user["id"], require_id=True)
        if state == "active":
            conn = get_db()
            if data == "set_toggle_notif":
                conn.execute("UPDATE user_settings SET notifications = 1 - notifications WHERE prive_id = ?", (user["prive_id"],))
            elif data == "set_toggle_theme":
                conn.execute("UPDATE user_settings SET appearance = CASE WHEN appearance='Dark' THEN 'Light' ELSE 'Dark' END WHERE prive_id = ?", (user["prive_id"],))
            else:
                conn.execute("UPDATE user_settings SET privacy_hide_balance = 1 - privacy_hide_balance WHERE prive_id = ?", (user["prive_id"],))
            conn.commit()
            conn.close()
        answer_callback(cb_id, "Updated!")
        handle_settings(chat_id, tg_user["id"])
    else:
        answer_callback(cb_id)

MINI_APP_HTML = """<!DOCTYPE html>
<html><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>PRIVE Wallet</title><script src="https://telegram.org/js/telegram-web-app.js"></script>
<style>
body{background:#070B14;color:#F8FAFC;font-family:sans-serif;padding:18px;margin:0}
.card{background:#0F172A;border:1px solid #1E293B;border-radius:16px;padding:18px;margin-bottom:14px}
.logo{font-weight:700;letter-spacing:.25em;font-size:16px;margin-bottom:16px}
.bal{font-size:30px;font-weight:700;margin:6px 0}
.row{display:flex;justify-content:space-between;padding:10px 0;border-bottom:1px solid #1E293B}
.row:last-child{border:none}
</style></head><body>
<div class="logo">PRIVE · WALLET</div>
<div class="card"><div style="color:#94A3B8;font-size:12px">TOTAL BALANCE</div><div class="bal">$ 0.00</div></div>
<div class="card" id="a"></div>
<script>
const tg=window.Telegram&&window.Telegram.WebApp;if(tg){tg.ready();tg.expand();}
document.getElementById("a").innerHTML=["USDT","USDC","BTC","ETH","SOL","TRX","BNB"].map(x=>`<div class="row"><b>${x}</b><span>0.00</span></div>`).join("");
</script></body></html>"""

@app.route("/")
def index():
    return render_template_string(MINI_APP_HTML)

@app.route("/health")
def health():
    return jsonify({"status": "ok", "service": "PRIVE Wallet V1"}), 200

@app.route("/webhook", methods=["POST"])
def webhook():
    if WEBHOOK_SECRET and request.headers.get("X-Telegram-Bot-Api-Secret-Token", "") != WEBHOOK_SECRET:
        return jsonify({"ok": False}), 403
    update = request.get_json(silent=True) or {}
    if "callback_query" in update:
        handle_callback(update["callback_query"])
        return jsonify({"ok": True}), 200
    msg = update.get("message") or {}
    text = (msg.get("text") or "").strip()
    chat_id = (msg.get("chat") or {}).get("id")
    tg_user = msg.get("from") or {}
    if not chat_id or not text:
        return jsonify({"ok": True}), 200
    cmd = text.split()[0].split("@")[0].lower()
    routes = {
        "/start": lambda: handle_start(chat_id, tg_user),
        "/balance": lambda: handle_balance(chat_id, tg_user.get("id")),
        "/assets": lambda: handle_assets(chat_id),
        "/deposit": lambda: handle_deposit(chat_id, tg_user.get("id")),
        "/withdraw": lambda: handle_withdraw(chat_id, tg_user.get("id")),
        "/account": lambda: handle_account(chat_id, tg_user.get("id")),
        "/security": lambda: handle_security(chat_id, tg_user.get("id")),
        "/sessions": lambda: handle_sessions(chat_id, tg_user.get("id")),
        "/apps": lambda: handle_apps(chat_id),
        "/settings": lambda: handle_settings(chat_id, tg_user.get("id")),
        "/support": lambda: handle_support(chat_id),
    }
    routes.get(cmd, lambda: handle_start(chat_id, tg_user))()
    return jsonify({"ok": True}), 200

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
