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

app = Flask(__name__)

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
        status TEXT DEFAULT 'active', -- active, restricted, under_review, blacklisted
        kyc_status TEXT DEFAULT 'Not Started', -- Not Started, Pending, Under Review, Approved, Rejected, Action Required, Expired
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
        tx_type TEXT NOT NULL, -- deposit, withdrawal, reserve, release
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
        status TEXT DEFAULT 'coming_soon', -- active, coming_soon
        url TEXT
    );
    """)

    # Seed default Mini Apps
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

    # NOTE: Production mein yahan custody provider API se real address allocate hoga.
    # Private keys kabhi code/env mein store nahi karni hain.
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
    # Purana reply keyboard hatao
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
        banner_url = f"{APP_URL}/static/file_000000004bec921196a05ca2f53bab65.png"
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
    # Option A: KYC mandatory before withdrawal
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
    kb = {"inline_keyboard": [[{"text": "💼 Open Wallet", "web_app": {"url": APP_URL}}, {"text": "⬅️ Back", "callb
