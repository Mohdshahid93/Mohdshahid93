import asyncio
import json
import os
import random
import sqlite3
import string
from contextlib import asynccontextmanager
from datetime import datetime

from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import Command
from aiogram.types import (
    InlineKeyboardMarkup,
    InlineKeyboardButton,
    ReplyKeyboardMarkup,
    KeyboardButton,
    WebAppInfo,
)
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

TOKEN = os.getenv("BOT_TOKEN", "9201262089:AAFhv49YxlGJE9_roFC682JPis_67ABse18")
CHANNEL_URL = "https://t.me/prive_network"
COMMUNITY_URL = "https://t.me/privehq"
MINI_APP_URL = "https://rad-babka-514f91.netlify.app"
LOGO_FILE = "logo_config.json"

bot = Bot(token=TOKEN)
dp = Dispatcher()

# Database Setup
conn = sqlite3.connect("prive_users.db", check_same_thread=False)
cur = conn.cursor()
cur.execute("""
CREATE TABLE IF NOT EXISTS users (
    tg_id INTEGER PRIMARY KEY,
    username TEXT,
    prive_id TEXT UNIQUE
)
""")
cur.execute("""
CREATE TABLE IF NOT EXISTS balances (
    tg_id INTEGER,
    symbol TEXT,
    amount REAL DEFAULT 0,
    PRIMARY KEY (tg_id, symbol)
)
""")
cur.execute("""
CREATE TABLE IF NOT EXISTS history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tg_id INTEGER,
    tx_type TEXT,
    symbol TEXT,
    amount REAL,
    address TEXT,
    created_at TEXT
)
""")
conn.commit()


def save_logo_id(file_id: str):
    with open(LOGO_FILE, "w") as f:
        json.dump({"logo_id": file_id}, f)


def get_logo_id():
    if os.path.exists(LOGO_FILE):
        with open(LOGO_FILE, "r") as f:
            return json.load(f).get("logo_id")
    return None


def get_user(tg_id: int):
    cur.execute("SELECT prive_id FROM users WHERE tg_id = ?", (tg_id,))
    row = cur.fetchone()
    return row[0] if row else None


def generate_prive_id() -> str:
    while True:
        digits = "".join(random.choices(string.digits, k=7))
        if digits.startswith("0"):
            continue
        pid = f"PRV{digits}"
        cur.execute("SELECT 1 FROM users WHERE prive_id = ?", (pid,))
        if not cur.fetchone():
            return pid


def create_user(tg_id: int, username: str) -> str:
    existing = get_user(tg_id)
    if existing:
        return existing
    pid = generate_prive_id()
    cur.execute(
        "INSERT INTO users (tg_id, username, prive_id) VALUES (?, ?, ?)",
        (tg_id, username or "", pid),
    )
    conn.commit()
    return pid


def get_balances(tg_id: int) -> dict:
    syms = ["USDT", "USDC", "BTC", "ETH", "SOL", "TRX", "BNB"]
    bal = {s: 0.0 for s in syms}
    cur.execute("SELECT symbol, amount FROM balances WHERE tg_id = ?", (tg_id,))
    for sym, amt in cur.fetchall():
        bal[sym] = amt
    return bal


# Keyboards
def onboarding_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🚀 Get Started", callback_data="onboard:get_started")]
    ])


def main_menu_kb():
    return ReplyKeyboardMarkup(
        keyboard=[
            [
                KeyboardButton(text="💼 My Wallet"),
                KeyboardButton(text="🚀 Open App", web_app=WebAppInfo(url=MINI_APP_URL)),
            ],
            [KeyboardButton(text="🔄 Instant Swap"), KeyboardButton(text="🛡 Escrow P2P")],
            [KeyboardButton(text="📊 Active Deals"), KeyboardButton(text="⚙️ Settings")],
        ],
        resize_keyboard=True,
        input_field_placeholder="Select an option below...",
    )


# Telegram Bot Handlers
@dp.message(F.photo)
async def save_banner_photo(msg: types.Message):
    save_logo_id(msg.photo[-1].file_id)
    await msg.answer("✅ <b>PRIVE Banner saved!</b> Ab /start bhejo.", parse_mode="HTML")


@dp.message(Command("reset", ignore_case=True))
async def reset_db(msg: types.Message):
    cur.execute("DELETE FROM users")
    cur.execute("DELETE FROM balances")
    cur.execute("DELETE FROM history")
    conn.commit()
    await msg.answer("♻️ <b>Database Reset!</b> Ab /start bhejo.", parse_mode="HTML")


@dp.message(Command("start", ignore_case=True))
async def start_cmd(msg: types.Message):
    existing_uid = get_user(msg.from_user.id)
    if existing_uid:
        text = (
            "👋 <b>Welcome back to PRIVE Wallet</b>\n\n"
            f"🆔 <b>PRIVE UID:</b> <code>{existing_uid}</code>\n"
            "🟢 <b>Status:</b> Unverified (Level 1)\n\n"
            f"📢 <a href='{CHANNEL_URL}'>Official Channel</a>  |  💬 <a href='{COMMUNITY_URL}'>Community</a>\n\n"
            "⬇️ Use the menu below to manage your assets."
        )
        logo_id = get_logo_id()
        if logo_id:
            await msg.answer_photo(photo=logo_id, caption=text, parse_mode="HTML", reply_markup=main_menu_kb())
        else:
            await msg.answer(text=text, parse_mode="HTML", reply_markup=main_menu_kb(), disable_web_page_preview=True)
        return

    caption = (
        "👋 <b>Welcome to PRIVE Wallet</b>\n"
        "Your private digital ecosystem for multi-asset crypto & escrow-protected P2P.\n\n"
        "⚡ <b>What you can do inside PRIVE:</b>\n"
        "💼 Multi-Chain Vault  |  🔄 Instant Swap\n"
        "💸 Zero-Fee UID Pay  |  🛡 Escrow P2P\n\n"
        "💎 <b>Supported Assets:</b>\n"
        "<code>USDT</code> · <code>USDC</code> · <code>BTC</code> · <code>ETH</code> · <code>SOL</code> · <code>TRX</code> · <code>BNB</code>\n\n"
        "🌐 <b>Official Network:</b>\n"
        f"📢 <a href='{CHANNEL_URL}'>Official Channel</a>  |  💬 <a href='{COMMUNITY_URL}'>Community</a>\n\n"
        "⬇️ Tap <b>🚀 Get Started</b> below to unlock your wallet!"
    )
    logo_id = get_logo_id()
    if logo_id:
        await msg.answer_photo(photo=logo_id, caption=caption, parse_mode="HTML", reply_markup=onboarding_kb())
    else:
        await msg.answer(text=caption, parse_mode="HTML", reply_markup=onboarding_kb(), disable_web_page_preview=True)


@dp.callback_query(F.data == "onboard:get_started")
async def cb_get_started(cb: types.CallbackQuery):
    prive_id = create_user(cb.from_user.id, cb.from_user.username)
    new_caption = (
        "🎉 <b>Your PRIVE Wallet is Ready!</b>\n\n"
        f"🆔 <b>PRIVE UID:</b> <code>{prive_id}</code>\n"
        "🟢 <b>Status:</b> Unverified (Level 1)\n\n"
        f"📢 <a href='{CHANNEL_URL}'>Official Channel</a>  |  💬 <a href='{COMMUNITY_URL}'>Community</a>"
    )
    if cb.message.photo:
        await cb.message.edit_caption(caption=new_caption, parse_mode="HTML", reply_markup=None)
    else:
        await cb.message.edit_text(text=new_caption, parse_mode="HTML", reply_markup=None, disable_web_page_preview=True)
    await cb.message.answer("⬇️ <b>Main Menu unlocked!</b>", parse_mode="HTML", reply_markup=main_menu_kb())
    await cb.answer("🚀 PRIVE UID Created!")


@dp.message(F.text == "💼 My Wallet")
async def menu_wallet(msg: types.Message):
    uid = get_user(msg.from_user.id) or "Not Found"
    bal = get_balances(msg.from_user.id)
    await msg.answer(
        f"💼 <b>My Wallet</b>\n\n"
        f"🆔 <b>UID:</b> <code>{uid}</code>\n"
        f"💵 <b>USDT:</b> <code>{bal['USDT']:.2f}</code>\n"
        f"💎 <b>BTC:</b> <code>{bal['BTC']:.4f}</code>\n",
        parse_mode="HTML",
    )


@dp.message(F.text.in_({"🔄 Instant Swap", "🛡 Escrow P2P", "📊 Active Deals", "⚙️ Settings"}))
async def menu_coming_soon(msg: types.Message):
    await msg.answer(f"⚡ <b>{msg.text}</b>\n\nModule ready.", parse_mode="HTML")


# FastAPI Server (runs alongside Telegram Bot)
@asynccontextmanager
async def lifespan(app: FastAPI):
    bot_task = asyncio.create_task(dp.start_polling(bot))
    yield
    bot_task.cancel()
    await bot.session.close()


app = FastAPI(title="PRIVE Wallet API", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class TxReq(BaseModel):
    tg_id: int
    symbol: str
    amount: float
    address: str = ""


@app.get("/")
def root():
    return {"status": "online", "service": "PRIVE Wallet Backend"}


@app.get("/api/user/{tg_id}")
def api_user(tg_id: int):
    uid = get_user(tg_id) or create_user(tg_id, "")
    cur.execute(
        "SELECT tx_type, symbol, amount, address, created_at FROM history WHERE tg_id = ? ORDER BY id DESC LIMIT 50",
        (tg_id,),
    )
    hist = [
        {"type": r[0], "sym": r[1], "amt": r[2], "addr": r[3], "time": r[4]}
        for r in cur.fetchall()
    ]
    return {"tg_id": tg_id, "prive_id": uid, "balances": get_balances(tg_id), "history": hist}


@app.post("/api/deposit")
def api_deposit(req: TxReq):
    if req.amount <= 0:
        raise HTTPException(400, "Invalid amount")
    cur.execute(
        "INSERT INTO balances (tg_id, symbol, amount) VALUES (?, ?, ?) "
        "ON CONFLICT(tg_id, symbol) DO UPDATE SET amount = amount + ?",
        (req.tg_id, req.symbol, req.amount, req.amount),
    )
    cur.execute(
        "INSERT INTO history (tg_id, tx_type, symbol, amount, address, created_at) VALUES (?, ?, ?, ?, ?, ?)",
        (req.tg_id, "Deposit", req.symbol, req.amount, req.address or "On-chain", datetime.now().strftime("%Y-%m-%d %H:%M")),
    )
    conn.commit()
    return {"ok": True, "balances": get_balances(req.tg_id)}


@app.post("/api/withdraw")
def api_withdraw(req: TxReq):
    bal = get_balances(req.tg_id).get(req.symbol, 0.0)
    if req.amount <= 0 or req.amount > bal:
        raise HTTPException(400, "Insufficient balance")
    cur.execute(
        "UPDATE balances SET amount = amount - ? WHERE tg_id = ? AND symbol = ?",
        (req.amount, req.tg_id, req.symbol),
    )
    cur.execute(
        "INSERT INTO history (tg_id, tx_type, symbol, amount, address, created_at) VALUES (?, ?, ?, ?, ?, ?)",
        (req.tg_id, "Withdraw", req.symbol, req.amount, req.address, datetime.now().strftime("%Y-%m-%d %H:%M")),
    )
    conn.commit()
    return {"ok": True, "balances": get_balances(req.tg_id)}
