import os
import hmac
import hashlib
import json
import sqlite3
import asyncio
import httpx
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from aiogram import Bot, Dispatcher, types
from aiogram.filters import CommandStart
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton, WebAppInfo

BOT_TOKEN = os.getenv("BOT_TOKEN", "")
MINI_APP_URL = "https://rad-babka-514f91.netlify.app"
NOWPAYMENTS_API_KEY = os.getenv("NOWPAYMENTS_API_KEY", "")
NOWPAYMENTS_IPN_SECRET = os.getenv("NOWPAYMENTS_IPN_SECRET", "")
WEBHOOK_URL = "https://mohdshahid93-1.onrender.com/api/webhook/nowpayments"
NP_BASE_URL = "https://api.nowpayments.io/v1"

# Database setup
conn = sqlite3.connect("wallet.db", check_same_thread=False)
cursor = conn.cursor()
cursor.execute("""
    CREATE TABLE IF NOT EXISTS users (
        user_id TEXT PRIMARY KEY,
        balance REAL DEFAULT 0.0
    )
""")
cursor.execute("""
    CREATE TABLE IF NOT EXISTS payments (
        payment_id TEXT PRIMARY KEY,
        user_id TEXT,
        currency TEXT,
        amount REAL,
        status TEXT
    )
""")
conn.commit()


def get_balance(user_id: str) -> float:
    cursor.execute("SELECT balance FROM users WHERE user_id = ?", (user_id,))
    row = cursor.fetchone()
    if row is None:
        cursor.execute("INSERT INTO users (user_id, balance) VALUES (?, 0.0)", (user_id,))
        conn.commit()
        return 0.0
    return row[0]


# Telegram Bot setup
bot = Bot(token=BOT_TOKEN) if BOT_TOKEN else None
dp = Dispatcher()


@dp.message(CommandStart())
async def cmd_start(message: types.Message):
    user_id = str(message.from_user.id)
    bal = get_balance(user_id)
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="Open PRIVE Wallet",
                    web_app=WebAppInfo(url=MINI_APP_URL),
                )
            ]
        ]
    )
    await message.answer(
        f"Welcome to PRIVE Wallet!\n\n"
        f"User ID: `{user_id}`\n"
        f"Balance: **${bal:.2f}**\n\n"
        f"Tap below to open your wallet:",
        reply_markup=kb,
        parse_mode="Markdown",
    )


async def run_bot():
    if bot:
        await bot.delete_webhook(drop_pending_updates=True)
        await dp.start_polling(bot)


@asynccontextmanager
async def lifespan(app: FastAPI):
    bot_task = None
    if bot:
        bot_task = asyncio.create_task(run_bot())
    yield
    if bot_task:
        bot_task.cancel()
    if bot:
        await bot.session.close()


app = FastAPI(lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/")
def home():
    return {
        "status": "ok",
        "service": "PRIVE Wallet Backend + Bot Live",
        "bot_enabled": bool(bot),
    }


@app.get("/api/balance/{user_id}")
def api_balance(user_id: str):
    return {"user_id": user_id, "balance": round(get_balance(user_id), 4)}


class DepositRequest(BaseModel):
    user_id: str
    amount: float
    currency: str = "usdttrc20"


@app.post("/api/deposit")
async def create_deposit(req: DepositRequest):
    if not NOWPAYMENTS_API_KEY:
        raise HTTPException(status_code=500, detail="NOWPAYMENTS_API_KEY missing in Render")

    headers = {
        "x-api-key": NOWPAYMENTS_API_KEY,
        "Content-Type": "application/json",
    }
    payload = {
        "price_amount": req.amount,
        "price_currency": "usd",
        "pay_currency": req.currency.lower(),
        "ipn_callback_url": WEBHOOK_URL,
        "order_id": f"{req.user_id}",
        "order_description": f"Deposit for Telegram user {req.user_id}",
    }

    async with httpx.AsyncClient() as client:
        r = await client.post(f"{NP_BASE_URL}/payment", json=payload, headers=headers, timeout=20.0)
        data = r.json()

    if r.status_code not in (200, 201):
        raise HTTPException(status_code=400, detail=data)

    payment_id = str(data.get("payment_id", ""))
    if payment_id:
        cursor.execute(
            "INSERT OR REPLACE INTO payments (payment_id, user_id, currency, amount, status) VALUES (?, ?, ?, ?, ?)",
            (payment_id, req.user_id, req.currency, req.amount, data.get("payment_status", "waiting")),
        )
        conn.commit()

    return {
        "payment_id": payment_id,
        "pay_address": data.get("pay_address"),
        "pay_amount": data.get("pay_amount"),
        "pay_currency": data.get("pay_currency"),
        "status": data.get("payment_status"),
    }


@app.post("/api/webhook/nowpayments")
async def nowpayments_webhook(request: Request):
    body_bytes = await request.body()
    data = json.loads(body_bytes.decode("utf-8"))

    sig_header = request.headers.get("x-nowpayments-sig", "")
    if NOWPAYMENTS_IPN_SECRET and sig_header:
        sorted_msg = json.dumps(data, separators=(",", ":"), sort_keys=True)
        expected_sig = hmac.new(
            NOWPAYMENTS_IPN_SECRET.encode("utf-8"),
            sorted_msg.encode("utf-8"),
            hashlib.sha512,
        ).hexdigest()
        if not hmac.compare_digest(expected_sig, sig_header):
            raise HTTPException(status_code=403, detail="Invalid IPN signature")

    payment_id = str(data.get("payment_id", ""))
    status = data.get("payment_status", "")
    user_id = str(data.get("order_id", ""))
    paid_usd = float(data.get("price_amount", 0.0))

    if status in ("finished", "confirmed") and payment_id and user_id:
        cursor.execute("SELECT status FROM payments WHERE payment_id = ?", (payment_id,))
        row = cursor.fetchone()
        if not row or row[0] not in ("finished", "confirmed"):
            get_balance(user_id)
            cursor.execute("UPDATE users SET balance = balance + ? WHERE user_id = ?", (paid_usd, user_id))
            cursor.execute(
                "INSERT OR REPLACE INTO payments (payment_id, user_id, currency, amount, status) VALUES (?, ?, ?, ?, ?)",
                (payment_id, user_id, data.get("pay_currency", ""), paid_usd, status),
            )
            conn.commit()

    return {"ok": True}
