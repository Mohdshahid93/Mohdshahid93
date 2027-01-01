import os
import sqlite3
import secrets
import hashlib
from datetime import datetime
from functools import wraps
import requests
from flask import Flask, request, jsonify, render_template_string

# =========================
# CONFIG & ENV
# =========================
BOT_TOKEN = os.environ.get("BOT_TOKEN", "").strip()
APP_URL = os.environ.get("APP_URL", "https://mohdshahid93-1.onrender.com").strip().rstrip("/")
WEBHOOK_SECRET = os.environ.get("WEBHOOK_SECRET", "PRIVE_Wallet_2027_Secure_91xK7p").strip()
DB_PATH = os.environ.get("DB_PATH", "prive_wallet.db")
SUPPORT_USERNAME = "@privein"
BANNER_FILENAME = "file_000000004bec921196a05ca2f53bab65.png"

# Supported assets (public metadata)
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
app = Flask(
    __name__,
    static_folder=os.path.join(BASE_DIR, "static"),
    static_url_path="/static"
)

# =========================
# DATABASE SETUP (SQLite)
# =========================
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
        username TEXT,
        first_name TEXT,
        prive_id TEXT UNIQUE,
        status TEXT DEFAULT 'active',
        kyc_status TEXT DEFAULT 'Not Started',
        security_ref TEXT,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    );

    CREATE TABLE IF NOT EXISTS wallet_balances (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        prive_id TEXT NOT NULL,
        asset TEXT NOT NULL,
        available REAL DEFAULT 0.0,
        locked REAL DEFAULT 0.0,
        pending REAL DEFAULT 0.0,
        UNIQUE(prive_id, asset)
    );

    CREATE TABLE IF NOT EXISTS deposit_addresses (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        prive_id TEXT NOT NULL,
        asset TEXT NOT NULL,
        network TEXT NOT NULL,
        address TEXT NOT NULL,
        status TEXT DEFAULT 'Active',
        created_at TEXT DEFAULT CURRENT_TIMESTAMP,
        UNIQUE(prive_id, asset, network)
    );

    CREATE TABLE IF NOT EXISTS wallet_ledger (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        prive_id TEXT NOT NULL,
        ref_id TEXT UNIQUE NOT NULL,
        tx_type TEXT NOT NULL,
        asset TEXT NOT NULL,
        network TEXT,
        amount REAL NOT NULL,
        fee REAL DEFAULT 0.0,
        status TEXT NOT NULL,
        tx_hash TEXT,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    );

    CREATE TABLE IF NOT EXISTS withdrawal_addresses (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        prive_id TEXT NOT NULL,
        asset TEXT NOT NULL,
        network TEXT NOT NULL,
        address TEXT NOT NULL,
        label TEXT,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    );

    CREATE TABLE IF NOT EXISTS user_settings (
        prive_id TEXT PRIMARY KEY,
        notifications INTEGER DEFAULT 1,
        language TEXT DEFAULT 'English',
        appearance TEXT DEFAULT 'Dark',
        currency TEXT DEFAULT 'USD',
        privacy_hide_balance INTEGER DEFAULT 0
    );

    CREATE TABLE IF NOT EXISTS active_sessions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        prive_id TEXT NOT NULL,
        device TEXT NOT NULL,
        platform TEXT DEFAULT 'Telegram',
        status TEXT DEFAULT 'Active',
        last_active TEXT DEFAULT CURRENT_TIMESTAMP
    );

    CREATE TABLE IF NOT EXISTS security_events (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        telegram_id INTEGER,
        prive_id TEXT,
        event_type TEXT NOT NULL,
        details TEXT,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    );

    CREATE TABLE IF NOT EXISTS support_tickets (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        ticket_id TEXT UNIQUE NOT NULL,
        telegram_id INTEGER NOT NULL,
        prive_id TEXT,
        category TEXT NOT NULL,
        status TEXT DEFAULT 'Open',
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    );

    CREATE TABLE IF NOT EXISTS mini_apps (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        code TEXT UNIQUE NOT NULL,
        name TEXT NOT NULL,
        description TEXT,
        status TEXT DEFAULT 'coming_soon',
        url TEXT
    );
    """)

    apps_seed = [
        ("prive_wallet", "💼 PRIVE Wallet", "Manage your digital assets.", "active", APP_URL),
        ("prive_mart", "🛍️ PRIVE Mart", "Coming Soon", "coming_soon", ""),
        ("prive_play", "🎮 PRIVE Play", "Coming Soon", "coming_soon", ""),
    ]
    for code, name, desc, status, url in apps_seed:
        cur.execute(
            "INSERT OR IGNORE INTO mini_apps (code, name, description, status, url) VALUES (?, ?, ?, ?, ?)",
            (code, name, desc, status, url)
        )

    conn.commit()
    conn.close()

init_db()

# =========================
# HELPERS
# =========================
def tg_api(method, payload):
    if not BOT_TOKEN:
        return {}
    try:
        r = requests.post(
            f"https://api.telegram.org/bot{BOT_TOKEN}/{method}",
            json=payload,
            timeout=10
        )
        return r.json()
    except Exception as e:
        print(f"TG API Error ({method}):", e)
        return {}

def send_message(chat_id, text, reply_markup=None, parse_mode="HTML"):
    payload = {
        "chat_id": chat_id,
        "text": text,
        "parse_mode": parse_mode,
        "disable_web_page_preview": True,
    }
    if reply_markup:
        payload["reply_markup"] = reply_markup
    return tg_api("sendMessage", payload)

def send_photo(chat_id, photo_url, caption, reply_markup=None, parse_mode="HTML"):
    payload = {
        "chat_id": chat_id,
        "photo": photo_url,
        "caption": caption,
        "parse_mode": parse_mode,
    }
    if reply_markup:
        payload["reply_markup"] = reply_markup
    return tg_api("sendPhoto", payload)

def answer_callback(callback_id, text="", show_alert=False):
    tg_api("answerCallbackQuery", {
        "callback_query_id": callback_id,
        "text": text,
        "show_alert": show_alert
    })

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
        (telegram_id, prive_id, event_type, details)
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
        (telegram_id, username or "", first_name or "", prive_id)
    )
    for asset in SUPPORTED_ASSETS:
        conn.execute(
            "INSERT OR IGNORE INTO wallet_balances (prive_id, asset, available, locked, pending) VALUES (?, ?, 0.0, 0.0, 0.0)",
            (prive_id, asset["symbol"])
        )
    conn.execute("INSERT OR IGNORE INTO user_settings (prive_id) VALUES (?)", (prive_id,))
    conn.execute(
        "INSERT INTO active_sessions (prive_id, device, platform, status) VALUES (?, 'Telegram Mobile', 'Telegram', 'Active')",
        (prive_id,)
    )
    conn.commit()
    user = conn.execute("SELECT * FROM users WHERE telegram_id = ?", (telegram_id,)).fetchone()
    conn.close()
    log_security_event(telegram_id, prive_id, "PRIVE_ID_CREATED", "Account created without KYC")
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
    total = 0.0
    for a in SUPPORTED_ASSETS:
        sym = a["symbol"]
        total += balances.get(sym, {}).get("available", 0.0) * a["price_usd"]
    return total

def get_or_create_deposit_address(prive_id, asset, network):
    conn = get_db()
    row = conn.execute(
        "SELECT address FROM deposit_addresses WHERE prive_id = ? AND asset = ? AND network = ?",
        (prive_id, asset, network)
    ).fetchone()
    if row:
        conn.close()
        return row["address"]

    digest = hashlib.sha256(f"{prive_id}:{asset}:{network}".encode()).hexdigest()[:24]
    placeholder = f"T{digest[:10]}...{digest[-6:]}" if network == "TRC20" else f"0x{digest[:8]}...{digest[-6:]}"
    conn.execute(
        "INSERT INTO deposit_addresses (prive_id, asset, network, address, status) VALUES (?, ?, ?, ?, 'Active')",
        (prive_id, asset, network, placeholder)
    )
    conn.commit()
    conn.close()
    return placeholder

# =========================
# KEYBOARDS
# =========================
def kb_guest_welcome():
    return {
        "inline_keyboard": [
            [{"text": "💼 Open Wallet", "web_app": {"url": APP_URL}}],
            [{"text": "🆔 Create PRIVE ID", "callback_data": "create_id"}],
        ]
    }

def kb_returning_welcome():
    return {
        "inline_keyboard": [
            [{"text": "🔵 Open Wallet", "web_app": {"url": APP_URL}}],
        ]
    }

def kb_guest_required():
    return {
        "inline_keyboard": [
            [{"text": "🆔 Create PRIVE ID", "callback_data": "create_id"}],
            [{"text": "💼 Explore PRIVE", "web_app": {"url": APP_URL}}],
        ]
    }

def kb_restricted():
    return {
        "inline_keyboard": [
            [{"text": "🎧 Contact Support", "url": "https://t.me/privein"}],
        ]
    }

def kb_open_wallet():
    return {
        "inline_keyboard": [
            [{"text": "💼 Open Wallet", "web_app": {"url": APP_URL}}],
        ]
    }

# =========================
# ACCESS CONTROL CHECK
# =========================
def check_access(chat_id, telegram_id, require_id=True):
    user = get_user(telegram_id)
    if user and user["status"] == "blacklisted":
        sec_ref = user["security_ref"] or gen_ref("PRV-SEC")
        send_message(
            chat_id,
            f"🚫 <b>ACCESS RESTRICTED</b>\n\n"
            f"Your access to PRIVE is currently restricted.\n\n"
            f"You cannot use PRIVE wallet services at this time.\n\n"
            f"If you believe this restriction is incorrect, please contact PRIVE Support.\n\n"
            f"Reference: <code>{sec_ref}</code>",
            kb_restricted()
        )
        log_security_event(telegram_id, user["prive_id"], "RESTRICTED_ACCESS_ATTEMPT", "Blocked command access")
        return None, "blacklisted"

    if require_id and not user:
        send_message(
            chat_id,
            "🔐 <b>PRIVE ID REQUIRED</b>\n\n"
            "You need a PRIVE ID to access this feature.\n\n"
            "Create your PRIVE ID to continue.",
            kb_guest_required()
        )
        return None, "guest"

    return user, "active" if user else "guest"

# =========================
# COMMAND HANDLERS (12 Commands)
# =========================
def handle_start(chat_id, tg_user):
    send_message(chat_id, "🔄 Updating menu...", {"remove_keyboard": True})

    user = get_user(tg_user["id"])
    if user and user["status"] == "blacklisted":
        check_access(chat_id, tg_user["id"], require_id=True)
        return

    if not user:
        caption = (
            "<b>WELCOME TO PRIVE ✨</b>\n"
            "Your private digital ecosystem. Manage your digital assets and access connected services through one platform.\n"
            "Choose how you'd like to proceed.\n\n"
            "💼 <b>Open Wallet</b>\nExplore the PRIVE app and its features.\n"
            "🆔 <b>Create PRIVE ID</b>\nSet up your PRIVE account in seconds.\n\n"
            "🛡️ Private. Connected. Built for you"
        )
        banner_url = f"{APP_URL}/static/{BANNER_FILENAME}"
        res = send_photo(chat_id, banner_url, caption, kb_guest_welcome())
        if not res.get("ok"):
            send_message(chat_id, caption, kb_guest_welcome())
    else:
        balances = get_balances(user["prive_id"])
        total_usd = get_total_usd(balances)
        send_message(
            chat_id,
            f"<b>WELCOME BACK 👋</b>\n\n"
            f"Good to have you back at PRIVE.\n\n"
            f"💼 <b>Your Balance</b>\n"
            f"<code>$ {total_usd:,.2f}</code>\n\n"
            f"🛡️ Your account. Your control.",
            kb_returning_welcome()
        )

def handle_balance(chat_id, tg_id):
    user, state = check_access(chat_id, tg_id, require_id=True)
    if state != "active":
        return
    b = get_balances(user["prive_id"])
    total_usd = get_total_usd(b)
    text = (
        f"💼 <b>YOUR PRIVE BALANCE</b>\n\n"
        f"<b>$ {total_usd:,.2f}</b>\n"
        f"Total estimated wallet value\n\n"
        f"<b>Asset Breakdown</b>\n"
        f"💵 USDT — {b['USDT']['available']:,.2f}\n"
        f"🪙 BTC — {b['BTC']['available']:.4f} BTC\n"
        f"🔷 ETH — {b['ETH']['available']:.4f} ETH\n\n"
        f"Updated just now"
    )
    kb = {
        "inline_keyboard": [
            [{"text": "📊 View All Assets", "callback_data": "view_all_assets"}],
            [{"text": "💼 Open Wallet", "web_app": {"url": APP_URL}}],
        ]
    }
    send_message(chat_id, text, kb)

def handle_assets(chat_id):
    lines = ["📊 <b>SUPPORTED ASSETS</b>\n"]
    for a in SUPPORTED_ASSETS:
        nets = ", ".join(a["networks"])
        lines.append(f"• <b>{a['symbol']}</b> ({a['name']}) — {nets}")
    send_message(chat_id, "\n".join(lines), kb_open_wallet())

def handle_deposit(chat_id, tg_id):
    user, state = check_access(chat_id, tg_id, require_id=True)
    if state != "active":
        return
    kb = {
        "inline_keyboard": [
            [{"text": "₮ USDT", "callback_data": "dep_asset:USDT"}, {"text": "USDC", "callback_data": "dep_asset:USDC"}],
            [{"text": "₿ BTC", "callback_data": "dep_asset:BTC"}, {"text": "Ξ ETH", "callback_data": "dep_asset:ETH"}],
            [{"text": "◎ SOL", "callback_data": "dep_asset:SOL"}, {"text": "TRX / BNB", "callback_data": "dep_asset:TRX"}],
            [{"text": "⬅️ Back to Wallet", "web_app": {"url": APP_URL}}],
        ]
    }
    send_message(
        chat_id,
        "💳 <b>PRIVE DEPOSIT</b>\n\nSelect the asset you want to deposit.",
        kb
    )

def handle_withdraw(chat_id, tg_id):
    user, state = check_access(chat_id, tg_id, require_id=True)
    if state != "active":
        return
    if user["kyc_status"] != "Approved":
        kb = {
            "inline_keyboard": [
                [{"text": "🔐 Complete KYC", "web_app": {"url": f"{APP_URL}#kyc"}}],
                [{"text": "Cancel", "callback_data": "noop"}],
            ]
        }
        send_message(
            chat_id,
            "🔐 <b>VERIFICATION REQUIRED</b>\n\n"
            "Complete identity verification before withdrawing funds from PRIVE.\n\n"
            f"Your PRIVE ID is active.\nYour KYC status: <b>{user['kyc_status']}</b>",
            kb
        )
        return

    kb = {
        "inline_keyboard": [
            [{"text": "USDT", "callback_data": "wd_asset:USDT"}, {"text": "USDC", "callback_data": "wd_asset:USDC"}],
            [{"text": "BTC", "callback_data": "wd_asset:BTC"}, {"text": "ETH", "callback_data": "wd_asset:ETH"}],
            [{"text": "SOL", "callback_data": "wd_asset:SOL"}, {"text": "TRX", "callback_data": "wd_asset:TRX"}],
            [{"text": "BNB", "callback_data": "wd_asset:BNB"}],
            [{"text": "💼 Open Wallet", "web_app": {"url": APP_URL}}],
        ]
    }
    send_message(
        chat_id,
        "💸 <b>WITHDRAW FUNDS</b>\n\nTransfer your available assets to an external wallet.\n\nSelect an asset to continue.",
        kb
    )

def handle_account(chat_id, tg_id):
    user, state = check_access(chat_id, tg_id, require_id=True)
    if state != "active":
        return
    uname = f"@{user['username']}" if user["username"] else "Not set"
    created = (user["created_at"] or "")[:10]
    text = (
        f"👤 <b>MY PRIVE ACCOUNT</b>\n\n"
        f"PRIVE ID: <code>{user['prive_id']}</code>\n"
        f"Username: {uname}\n"
        f"Account Status: <b>{user['status'].title()}</b>\n"
        f"Verification: <b>{user['kyc_status']}</b>\n"
        f"Account Created: {created}\n\n"
        f"<b>ACCOUNT OPTIONS</b>"
    )
    kb = {
        "inline_keyboard": [
            [{"text": "🆔 Profile", "callback_data": "acc_profile"}, {"text": "🛡️ Security", "callback_data": "open_security"}],
            [{"text": "📱 Active Sessions", "callback_data": "open_sessions"}, {"text": "🔐 Verification Status", "callback_data": "acc_kyc"}],
            [{"text": "💼 Open Wallet", "web_app": {"url": APP_URL}}],
        ]
    }
    send_message(chat_id, text, kb)

def handle_security(chat_id, tg_id):
    user, state = check_access(chat_id, tg_id, require_id=True)
    if state != "active":
        return
    text = (
        "🛡️ <b>SECURITY CENTER</b>\n\n"
        "Protect your PRIVE account.\n\n"
        "<b>SECURITY STATUS</b>\n"
        "Account Protection: <b>Active</b>"
    )
    kb = {
        "inline_keyboard": [
            [{"text": "🔐 Two-Step Verification", "callback_data": "sec_2fa"}],
            [{"text": "📱 Active Sessions", "callback_data": "open_sessions"}],
            [{"text": "🔑 Change Authentication", "callback_data": "sec_auth"}],
            [{"text": "🚨 Emergency Recovery", "callback_data": "sec_recovery"}],
            [{"text": "🔔 Security Notifications", "callback_data": "sec_notif"}],
            [{"text": "📋 Security Activity", "callback_data": "sec_logs"}],
            [{"text": "💼 Open Wallet", "web_app": {"url": APP_URL}}, {"text": "⬅️ Back", "callback_data": "open_account"}],
        ]
    }
    send_message(chat_id, text, kb)

def handle_sessions(chat_id, tg_id):
    user, state = check_access(chat_id, tg_id, require_id=True)
    if state != "active":
        return
    conn = get_db()
    rows = conn.execute("SELECT device, platform, status, last_active FROM active_sessions WHERE prive_id = ?", (user["prive_id"],)).fetchall()
    conn.close()
    lines = ["📱 <b>ACTIVE SESSIONS</b>\n"]
    if not rows:
        lines.append("No active sessions recorded.")
    for r in rows:
        lines.append(f"• <b>{r['device']}</b> ({r['platform']}) — {r['status']}\n  Last active: {r['last_active']}")
    kb = {"inline_keyboard": [[{"text": "💼 Open Wallet", "web_app": {"url": APP_URL}}, {"text": "⬅️ Back", "callback_data": "open_security"}]]}
    send_message(chat_id, "\n".join(lines), kb)

def handle_apps(chat_id):
    conn = get_db()
    apps_list = conn.execute("SELECT code, name, description, status, url FROM mini_apps ORDER BY id ASC").fetchall()
    conn.close()
        lines = ["✨ <b>PRIVE MINI APPS</b>\n\nExplore services connected to PRIVE.\n\n<b>AVAILABLE APPS</b>"]
    buttons = []
    for a in apps_list:
        lines.append(f"\n{a['name']}\n{a['description']}")
        if a["status"] == "active" and a["url"]:
            buttons.append([{"text": a["name"], "web_app": {"url": a["url"]}}])
        else:
            buttons.append([{"text": f"{a['name']} (Coming Soon)", "callback_data": "app_coming_soon"}])
    send_message(chat_id, "\n".join(lines), {"inline_keyboard": buttons})

def handle_settings(chat_id, tg_id):
    user, state = check_access(chat_id, tg_id, require_id=True)
    if state != "active":
        return
    conn = get_db()
    s = conn.execute("SELECT * FROM user_settings WHERE prive_id = ?", (user["prive_id"],)).fetchone()
    conn.close()
    notif = "ON" if s["notifications"] else "OFF"
    hide = "ON" if s["privacy_hide_balance"] else "OFF"
    text = (
        "⚙️ <b>ACCOUNT SETTINGS</b>\n\n"
        "Manage your PRIVE preferences.\n"
        "Changes save automatically."
    )
    kb = {
        "inline_keyboard": [
            [{"text": f"🔔 Notifications: {notif}", "callback_data": "set_toggle_notif"}],
            [{"text": f"🌐 Language: {s['language']}", "callback_data": "set_lang"}],
            [{"text": f"🎨 Appearance: {s['appearance']}", "callback_data": "set_toggle_theme"}],
            [{"text": f"💱 Default Currency: {s['currency']}", "callback_data": "set_currency"}],
            [{"text": f"🔐 Hide Balance: {hide}", "callback_data": "set_toggle_privacy"}],
            [{"text": "💼 Open Wallet", "web_app": {"url": APP_URL}}],
        ]
    }
    send_message(chat_id, text, kb)

def handle_support(chat_id):
    text = (
        "🎧 <b>PRIVE SUPPORT</b>\n\n"
        "Welcome to PRIVE Support.\n\n"
        "Need assistance? Choose a category to get help with your issue.\n\n"
        f"Official Support: <b>{SUPPORT_USERNAME}</b>"
    )
    kb = {
        "inline_keyboard": [
            [{"text": "👤 Account & PRIVE ID", "callback_data": "sup_cat:Account & PRIVE ID"}],
            [{"text": "💰 Deposit Issues", "callback_data": "sup_cat:Deposit Issues"}],
            [{"text": "💸 Withdrawal Issues", "callback_data": "sup_cat:Withdrawal Issues"}],
            [{"text": "🛡️ Security & Recovery", "callback_data": "sup_cat:Security & Recovery"}],
            [{"text": "📲 Mini App Issues", "callback_data": "sup_cat:Mini App Issues"}],
            [{"text": "⚙️ Other Issues", "callback_data": "sup_cat:Other Issues"}],
            [{"text": "🎫 My Support Tickets", "callback_data": "sup_my_tickets"}],
            [{"text": "🎧 Contact Support (@privein)", "url": "https://t.me/privein"}],
            [{"text": "💼 Open Wallet", "web_app": {"url": APP_URL}}],
        ]
    }
    send_message(chat_id, text, kb)

def handle_help(chat_id):
    text = (
        "📖 <b>PRIVE HELP CENTER</b>\n\n"
        "Welcome to PRIVE Help.\n\n"
        "Here are the available commands to manage your PRIVE account.\n\n"
        "<b>AVAILABLE COMMANDS</b>\n"
        "/start — Welcome & Open Wallet\n"
        "/balance — View Wallet Balance\n"
        "/assets — Supported Assets\n"
        "/deposit — Deposit Funds\n"
        "/withdraw — Withdraw Funds\n"
        "/account — Account Information\n"
        "/security — Security Settings\n"
        "/sessions — Active Sessions\n"
        "/apps — PRIVE Mini Apps\n"
        "/settings — Account Preferences\n"
        "/support — Contact Support\n\n"
        f"Need assistance?\n🎧 Contact Support: <b>{SUPPORT_USERNAME}</b>"
    )
    kb = {
        "inline_keyboard": [
            [{"text": "💼 Open Wallet", "web_app": {"url": APP_URL}}],
            [{"text": "🎧 Contact Support", "url": "https://t.me/privein"}],
        ]
    }
    send_message(chat_id, text, kb)

def handle_callback(cb):
    cb_id = cb["id"]
    data = cb.get("data", "")
    msg = cb.get("message", {})
    chat_id = msg.get("chat", {}).get("id")
    from_u = cb.get("from", {})
    tg_id = from_u.get("id")

    if data == "noop":
        answer_callback(cb_id)
        return

    if data == "app_coming_soon":
        answer_callback(cb_id, "Coming Soon! Stay tuned.", show_alert=True)
        return

    if data == "create_id":
        user = get_user(tg_id)
        if user and user["status"] == "blacklisted":
            answer_callback(cb_id, "Access restricted.", show_alert=True)
            return
        user = create_prive_id(tg_id, from_u.get("username"), from_u.get("first_name"))
        answer_callback(cb_id, "PRIVE ID Created!")
        kb = {
            "inline_keyboard": [
                [{"text": "💼 Open Wallet", "web_app": {"url": APP_URL}}],
                [{"text": "⚙️ Account Settings", "callback_data": "open_settings"}],
            ]
        }
        send_message(
            chat_id,
            f"🎉 <b>PRIVE ID CREATED</b>\n\n"
            f"Your account is ready.\n\n"
            f"PRIVE ID: <code>{user['prive_id']}</code>\n"
            f"Account Status: <b>Active</b>\n"
            f"KYC Status: <b>{user['kyc_status']}</b>",
            kb
        )
        return

    if data == "view_all_assets":
        answer_callback(cb_id)
        handle_assets(chat_id)
        return

    if data == "open_account":
        answer_callback(cb_id)
        handle_account(chat_id, tg_id)
        return

    if data == "open_security":
        answer_callback(cb_id)
        handle_security(chat_id, tg_id)
        return

    if data == "open_sessions":
        answer_callback(cb_id)
        handle_sessions(chat_id, tg_id)
        return

    if data == "open_settings":
        answer_callback(cb_id)
        handle_settings(chat_id, tg_id)
        return

    if data == "acc_profile":
        answer_callback(cb_id)
        user = get_user(tg_id)
        if user:
            send_message(
                chat_id,
                f"🆔 <b>PRIVE PROFILE</b>\n\n"
                f"PRIVE ID: <code>{user['prive_id']}</code>\n"
                f"Name: {user['first_name'] or '—'}\n"
                f"Username: @{user['username'] or '—'}\n\n"
                f"<i>Note: Your PRIVE ID is permanent.</i>"
            )
        return

    if data == "acc_kyc":
        answer_callback(cb_id)
        user = get_user(tg_id)
        if user:
            send_message(
                chat_id,
                f"🔐 <b>VERIFICATION STATUS</b>\n\n"
                f"PRIVE ID: <code>{user['prive_id']}</code>\n"
                f"KYC Status: <b>{user['kyc_status']}</b>\n\n"
                "KYC is required before withdrawing funds.",
                kb_open_wallet()
            )
        return

    if data.startswith("dep_asset:"):
        asset = data.split(":")[1]
        answer_callback(cb_id)
        a_obj = next((a for a in SUPPORTED_ASSETS if a["symbol"] == asset), None)
        if not a_obj:
            return
        btns = [[{"text": f"{net}", "callback_data": f"dep_net:{asset}:{net}"}] for net in a_obj["networks"]]
        btns.append([{"text": "⬅️ Back", "callback_data": "noop"}])
        send_message(chat_id, f"🌐 <b>SELECT NETWORK</b>\n\nAsset: <b>{asset}</b>\nChoose your deposit network.", {"inline_keyboard": btns})
        return

    if data.startswith("dep_net:"):
        _, asset, net = data.split(":")
        user = get_user(tg_id)
        answer_callback(cb_id)
        if not user:
            return
        addr = get_or_create_deposit_address(user["prive_id"], asset, net)
        send_message(
            chat_id,
            f"<b>{asset} DEPOSIT — {net}</b>\n\n"
            f"<b>DEPOSIT ADDRESS</b>\n<code>{addr}</code>\n\n"
            f"Minimum deposit: Provider-defined\n\n"
            f"⚠️ Send only <b>{asset}</b> through <b>{net}</b>. Other networks may result in loss of funds.\n\n"
            f"<i>Note: Address allocation is in V1 preview mode. Custody provider integration required for live deposits.</i>",
            kb_open_wallet()
        )
        return

    if data.startswith("wd_asset:"):
        asset = data.split(":")[1]
        answer_callback(cb_id)
        send_message(chat_id, f"💸 <b>WITHDRAW {asset}</b>\n\nWithdrawal processing requires live custody provider integration. Open the Mini App to preview the interface.", kb_open_wallet())
        return

    if data in ("sec_2fa", "sec_auth", "sec_recovery", "sec_notif"):
        answer_callback(cb_id, "Security module active in V1 blueprint.")
        return

    if data == "sec_logs":
        answer_callback(cb_id)
        user = get_user(tg_id)
        if not user:
            return
        conn = get_db()
        logs = conn.execute("SELECT event_type, created_at FROM security_events WHERE prive_id = ? ORDER BY id DESC LIMIT 5", (user["prive_id"],)).fetchall()
        conn.close()
        lines = ["📋 <b>SECURITY ACTIVITY</b>\n"]
        for l in logs:
            lines.append(f"• {l['event_type']} — {l['created_at']}")
        send_message(chat_id, "\n".join(lines))
        return

    if data.startswith("set_toggle_"):
        user = get_user(tg_id)
        if not user:
            answer_callback(cb_id)
            return
        conn = get_db()
        s = conn.execute("SELECT * FROM user_settings WHERE prive_id = ?", (user["prive_id"],)).fetchone()
        if data == "set_toggle_notif":
            conn.execute("UPDATE user_settings SET notifications = ? WHERE prive_id = ?", (0 if s["notifications"] else 1, user["prive_id"]))
        elif data == "set_toggle_theme":
            new_t = "Light" if s["appearance"] == "Dark" else "Dark"
            conn.execute("UPDATE user_settings SET appearance = ? WHERE prive_id = ?", (new_t, user["prive_id"]))
        elif data == "set_toggle_privacy":
            conn.execute("UPDATE user_settings SET privacy_hide_balance = ? WHERE prive_id = ?", (0 if s["privacy_hide_balance"] else 1, user["prive_id"]))
        conn.commit()
        conn.close()
        answer_callback(cb_id, "Saved!")
        handle_settings(chat_id, tg_id)
        return

    if data == "set_lang":
        user = get_user(tg_id)
        if not user:
            answer_callback(cb_id)
            return
        conn = get_db()
        cur_lang = conn.execute("SELECT language FROM user_settings WHERE prive_id = ?", (user["prive_id"],)).fetchone()["language"]
        nxt = "Hindi" if cur_lang == "English" else ("Hinglish" if cur_lang == "Hindi" else "English")
        conn.execute("UPDATE user_settings SET language = ? WHERE prive_id = ?", (nxt, user["prive_id"]))
        conn.commit()
        conn.close()
        answer_callback(cb_id, f"Language: {nxt}")
        handle_settings(chat_id, tg_id)
        return

    if data == "set_currency":
        user = get_user(tg_id)
        if not user:
            answer_callback(cb_id)
            return
        conn = get_db()
        cur_c = conn.execute("SELECT currency FROM user_settings WHERE prive_id = ?", (user["prive_id"],)).fetchone()["currency"]
        nxt = "INR" if cur_c == "USD" else "USD"
        conn.execute("UPDATE user_settings SET currency = ? WHERE prive_id = ?", (nxt, user["prive_id"]))
        conn.commit()
        conn.close()
        answer_callback(cb_id, f"Currency: {nxt}")
        handle_settings(chat_id, tg_id)
        return

    if data.startswith("sup_cat:"):
        cat = data.split(":", 1)[1]
        user = get_user(tg_id)
        tkt_id = gen_ref("PRV-TKT")
        conn = get_db()
        conn.execute(
            "INSERT INTO support_tickets (ticket_id, telegram_id, prive_id, category, status) VALUES (?, ?, ?, ?, 'Open')",
            (tkt_id, tg_id, user["prive_id"] if user else None, cat)
        )
        conn.commit()
        conn.close()
        answer_callback(cb_id, "Ticket created!")
        kb = {
            "inline_keyboard": [
                [{"text": "🎧 Contact Support (@privein)", "url": "https://t.me/privein"}],
                [{"text": "💼 Open Wallet", "web_app": {"url": APP_URL}}],
            ]
        }
        send_message(
            chat_id,
            f"🎫 <b>SUPPORT TICKET CREATED</b>\n\n"
            f"Your support request has been submitted.\n\n"
            f"Ticket ID: <code>{tkt_id}</code>\n"
            f"Category: <b>{cat}</b>\n"
            f"Status: <b>Open</b>\n\n"
            f"Our team will review your request.",
            kb
        )
        return

    if data == "sup_my_tickets":
        answer_callback(cb_id)
        conn = get_db()
        rows = conn.execute("SELECT ticket_id, category, status, created_at FROM support_tickets WHERE telegram_id = ? ORDER BY id DESC LIMIT 10", (tg_id,)).fetchall()
        conn.close()
        if not rows:
            send_message(chat_id, "🎫 <b>MY SUPPORT TICKETS</b>\n\nYou have no support tickets yet.")
            return
        lines = ["🎫 <b>MY SUPPORT TICKETS</b>\n"]
        for r in rows:
            lines.append(f"• <code>{r['ticket_id']}</code> — {r['category']}\n  Status: <b>{r['status']}</b>")
        send_message(chat_id, "\n".join(lines))
        return

    answer_callback(cb_id)

@app.route("/webhook", methods=["POST"])
def telegram_webhook():
    secret_header = request.headers.get("X-Telegram-Bot-Api-Secret-Token")
    if WEBHOOK_SECRET and secret_header and secret_header != WEBHOOK_SECRET:
        return jsonify({"ok": False, "error": "Unauthorized"}), 403

    update = request.get_json(silent=True) or {}

    if "callback_query" in update:
        handle_callback(update["callback_query"])
        return jsonify({"ok": True})

    msg = update.get("message") or update.get("edited_message")
    if not msg:
        return jsonify({"ok": True})

    chat_id = msg.get("chat", {}).get("id")
    tg_user = msg.get("from", {})
    tg_id = tg_user.get("id")
    text = (msg.get("text") or "").strip()

    if not chat_id or not text:
        return jsonify({"ok": True})

    cmd = text.split()[0].split("@")[0].lower()

    if cmd == "/start":
        handle_start(chat_id, tg_user)
    elif cmd == "/balance":
        handle_balance(chat_id, tg_id)
    elif cmd == "/assets":
        handle_assets(chat_id)
    elif cmd == "/deposit":
        handle_deposit(chat_id, tg_id)
    elif cmd == "/withdraw":
        handle_withdraw(chat_id, tg_id)
    elif cmd == "/account":
        handle_account(chat_id, tg_id)
    elif cmd == "/security":
        handle_security(chat_id, tg_id)
    elif cmd == "/sessions":
        handle_sessions(chat_id, tg_id)
    elif cmd == "/apps":
        handle_apps(chat_id)
    elif cmd == "/settings":
        handle_settings(chat_id, tg_id)
    elif cmd == "/support":
        handle_support(chat_id)
    elif cmd == "/help":
        handle_help(chat_id)
    else:
        handle_help(chat_id)

    return jsonify({"ok": True})

@app.route("/health")
def health():
    return jsonify({"status": "ok", "service": "PRIVE Wallet V1"})

MINI_APP_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>PRIVE Wallet</title>
<script src="https://telegram.org/js/telegram-web-app.js"></script>
<style>
  :root { --bg:#0d1321; --card:#172033; --border:#273452; --text:#f3f6ff; --muted:#9fb0d0; --accent:#7c8cff; }
  * { box-sizing:border-box; margin:0; padding:0; font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif; }
  body { background:var(--bg); color:var(--text); padding:20px 16px 40px; }
  .brand { font-size:24px; font-weight:800; letter-spacing:2px; }
  .tagline { font-size:11px; color:var(--muted); letter-spacing:1.5px; margin-top:2px; margin-bottom:18px; }
  .tabs { display:flex; gap:8px; overflow-x:auto; margin-bottom:22px; }
  .tab { background:#e8ecf8; color:#111827; border:none; border-radius:10px; padding:10px 16px; font-weight:700; font-size:14px; cursor:pointer; white-space:nowrap; }
  .tab.active { background:var(--accent); color:#fff; }
  .eyebrow { font-size:11px; letter-spacing:1.5px; color:var(--muted); text-transform:uppercase; margin-bottom:8px; }
  h1 { font-size:28px; margin-bottom:8px; }
  .sub { color:var(--muted); font-size:14px; margin-bottom:18px; }
  .card { background:var(--card); border:1px solid var(--border); border-radius:16px; padding:20px; margin-bottom:16px; }
  .bal-label { color:var(--muted); font-size:13px; margin-bottom:6px; }
  .bal-value { font-size:32px; font-weight:800; margin-bottom:6px; }
  .bal-note { color:var(--muted); font-size:13px; margin-bottom:16px; }
  .actions { display:flex; gap:10px; }
  .btn { border:none; border-radius:10px; padding:10px 16px; font-weight:700; cursor:pointer; font-size:14px; }
  .btn-primary { background:#f3f6ff; color:#0d1321; }
  .btn-sec { background:#232f4b; color:#e5ecff; }
  .section-title { font-size:18px; font-weight:700; margin:18px 0 12px; }
  .asset-row { display:flex; justify-content:space-between; align-items:center; background:var(--card); border:1px solid var(--border); border-radius:14px; padding:16px; margin-bottom:10px; }
  .asset-sym { font-weight:700; font-size:16px; }
  .asset-name { color:var(--muted); font-size:13px; }
  .hidden { display:none; }
</style>
</head>
<body>
  <div class="brand">PRIVE</div>
  <div class="tagline">A PRIVATE DIGITAL ECOSYSTEM</div>

  <div class="tabs">
    <button class="tab active" onclick="showTab('home', this)">Home</button>
    <button class="tab" onclick="showTab('assets', this)">Assets</button>
    <button class="tab" onclick="showTab('apps', this)">Mini Apps</button>
    <button class="tab" onclick="showTab('account', this)">Account</button>
  </div>

  <div id="tab-home">
    <div class="eyebrow">YOUR DIGITAL ASSETS</div>
    <h1>Welcome to PRIVE</h1>
    <p class="sub">Your digital assets, organised in one place.</p>
    <div class="card">
      <div class="bal-label">Wallet balance</div>
      <div class="bal-value">Demo mode</div>
      <div class="bal-note">Real balances are not connected yet.</div>
      <div class="actions">
        <button class="btn btn-primary" onclick="alert('Use /deposit in the bot for deposit preview.')">Receive</button>
        <button class="btn btn-sec" onclick="alert('KYC verification required before withdrawal. Use /withdraw in the bot.')">Send</button>
        <button class="btn btn-sec" onclick="alert('Swap is not enabled in V1.')">Swap</button>
      </div>
    </div>
    <div class="section-title">Your assets</div>
    <div class="asset-row"><div><div class="asset-sym">USDT</div><div class="asset-name">Tether</div></div><div class="asset-sym">0.00</div></div>
    <div class="asset-row"><div><div class="asset-sym">USDC</div><div class="asset-name">USD Coin</div></div><div class="asset-sym">0.00</div></div>
  </div>

  <div id="tab-assets" class="hidden">
    <div class="section-title">Supported Assets</div>
    <div class="asset-row"><div><div class="asset-sym">USDT</div><div class="asset-name">TRC20 • BEP20 • ERC20 • Polygon</div></div><div class="asset-sym">0.00</div></div>
    <div class="asset-row"><div><div class="asset-sym">USDC</div><div class="asset-name">ERC20 • BEP20 • Polygon</div></div><div class="asset-sym">0.00</div></div>
    <div class="asset-row"><div><div class="asset-sym">BTC</div><div class="asset-name">Bitcoin</div></div><div class="asset-sym">0.0000</div></div>
    <div class="asset-row"><div><div class="asset-sym">ETH</div><div class="asset-name">Ethereum</div></div><div class="asset-sym">0.0000</div></div>
    <div class="asset-row"><div><div class="asset-sym">SOL</div><div class="asset-name">Solana</div></div><div class="asset-sym">0.00</div></div>
    <div class="asset-row"><div><div class="asset-sym">TRX</div><div class="asset-name">TRON</div></div><div class="asset-sym">0.00</div></div>
    <div class="asset-row"><div><div class="asset-sym">BNB</div><div class="asset-name">BNB Smart Chain</div></div><div class="asset-sym">0.00</div></div>
  </div>

  <div id="tab-apps" class="hidden">
    <div class="section-title">PRIVE Mini Apps</div>
        <div class="asset-row"><div><div class="asset-sym">💼 PRIVE Wallet</div><div class="asset-name">Manage your digital assets</div></div><div class="asset-name">Active</div></div>
    <div class="asset-row"><div><div class="asset-sym">🛍️ PRIVE Mart</div><div class="asset-name">Coming Soon</div></div><div class="asset-name">Soon</div></div>
    <div class="asset-row"><div><div class="asset-sym">🎮 PRIVE Play</div><div class="asset-name">Coming Soon</div></div><div class="asset-name">Soon</div></div>
  </div>

  <div id="tab-account" class="hidden">
    <div class="section-title">Account</div>
    <div class="card">
      <div class="bal-label">PRIVE ID & Verification</div>
      <div class="bal-note">Use <b>/account</b>, <b>/security</b>, <b>/settings</b>, or <b>/support</b> in Telegram chat to manage your profile and tickets.</div>
      <div class="actions">
        <button class="btn btn-primary" onclick="alert('KYC verification flow connects to your approved KYC provider in production.')">Complete KYC</button>
      </div>
    </div>
  </div>

<script>
  if (window.Telegram && window.Telegram.WebApp) {
    window.Telegram.WebApp.ready();
    window.Telegram.WebApp.expand();
  }
  function showTab(name, el) {
    ['home','assets','apps','account'].forEach(t => {
      document.getElementById('tab-' + t).classList.add('hidden');
    });
    document.getElementById('tab-' + name).classList.remove('hidden');
    document.querySelectorAll('.tab').forEach(b => b.classList.remove('active'));
    el.classList.add('active');
  }
</script>
</body>
</html>
"""

@app.route("/")
def index():
    return render_template_string(MINI_APP_HTML)

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))

