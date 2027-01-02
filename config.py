import os
import queue
import threading
import logging
import requests

from flask import Flask, request, jsonify
from sqlalchemy import text

from config import Config
from database import SessionLocal, init_db

from models import (
    User,
    Transaction,
    TelegramUpdate
)

from wallet import (
    get_or_create_user,
    get_balances,
    balance_message
)

from telegram import (
    send_message,
    send_welcome,
    webapp_keyboard
)

from security import verify_telegram_data


# =====================================
# APP CONFIGURATION
# =====================================

app = Flask(__name__)

app.config.from_object(Config)

logging.basicConfig(level=logging.INFO)

logger = logging.getLogger("PRIVE-WALLET")

init_db()


# =====================================
# TELEGRAM API
# =====================================

BOT_API = (
    f"https://api.telegram.org/bot{Config.BOT_TOKEN}"
)


def telegram_api(method, payload):

    try:

        response = requests.post(
            f"{BOT_API}/{method}",
            json=payload,
            timeout=15
        )

        response.raise_for_status()

        result = response.json()

        if not result.get("ok"):
            logger.error(
                "Telegram API error: %s",
                result
            )

        return result

    except requests.RequestException:

        logger.exception(
            "Telegram request failed: %s",
            method
        )

        return None


# =====================================
# REGISTER WEBHOOK + COMMAND MENU
# =====================================

def register_telegram():

    if not Config.BOT_TOKEN:
        logger.error("BOT_TOKEN is missing")
        return

    webhook_url = (
        Config.WEBAPP_URL.rstrip("/")
        + "/webhook"
    )

    secret = os.getenv(
        "TELEGRAM_WEBHOOK_SECRET",
        ""
    )

    payload = {
        "url": webhook_url,
        "allowed_updates": ["message"]
    }

    if secret:
        payload["secret_token"] = secret

    result = telegram_api(
        "setWebhook",
        payload
    )

    logger.info(
        "Webhook registration result: %s",
        result
    )

    commands = [
        {"command": "start", "description": "Open PRIVE Wallet"},
        {"command": "balance", "description": "View all balances"},
        {"command": "assets", "description": "Supported assets"},
        {"command": "transactions", "description": "Transaction history"},
        {"command": "deposit", "description": "Deposit assets"},
        {"command": "withdraw", "description": "Withdraw assets"},
        {"command": "swap", "description": "Swap assets"},
        {"command": "account", "description": "PRIVE account"},
        {"command": "security", "description": "Security settings"},
        {"command": "sessions", "description": "Active sessions"},
        {"command": "apps", "description": "Connected apps"},
        {"command": "settings", "description": "Wallet settings"},
        {"command": "support", "description": "Contact support"},
        {"command": "help", "description": "Help"}
    ]

    telegram_api(
        "setMyCommands",
        {"commands": commands}
    )


# =====================================
# BACKGROUND UPDATE QUEUE
# =====================================

update_queue = queue.Queue(maxsize=1000)


def process_update(update):

    db = SessionLocal()

    try:

        update_id = update.get("update_id")

        if update_id is None:
            return

        existing = db.query(
            TelegramUpdate
        ).filter_by(
            update_id=update_id
        ).first()

        if existing and existing.processed:
            return

        if not existing:

            existing = TelegramUpdate(
                update_id=update_id,
                processed=False
            )

            db.add(existing)
            db.commit()

        handle_telegram_update(
            db,
            update
        )

        existing.processed = True

        db.commit()

        logger.info(
            "Telegram update processed: %s",
            update_id
        )

    except Exception:

        db.rollback()

        logger.exception(
            "Update processing error"
        )

    finally:

        db.close()


def worker():

    logger.info("PRIVE Telegram worker started")

    while True:

        update = update_queue.get()

        try:

            process_update(update)

        except Exception:

            logger.exception("Worker failed")

        finally:

            update_queue.task_done()


threading.Thread(
    target=worker,
    daemon=True
).start()


# =====================================
# COMMAND HANDLER
# =====================================

def handle_telegram_update(db, update):

    message = update.get("message")

    if not message:
        return

    sender = message.get("from", {})

    chat_id = message["chat"]["id"]

    tg_id = str(sender.get("id", ""))

    username = sender.get("username")

    first_name = sender.get("first_name", "")

    user_text = message.get("text", "").strip()

    if not tg_id:
        return

    user = get_or_create_user(
        db,
        tg_id,
        username,
        first_name
    )

    command = user_text.lower().strip()

    if command.startswith("/"):
        command = command.split()[0].split("@")[0]

    # =================================
    # START
    # =================================

    if command == "/start":

        send_welcome(chat_id)

        send_message(
            chat_id,
            "Open your PRIVE Wallet:",
            webapp_keyboard()
        )

        return

    # =================================
    # BALANCE
    # =================================

    if command in ("/balance", "💰 balance"):

        send_message(
            chat_id,
            balance_message(db, user.id)
        )

        return

    # =================================
    # ASSETS
    # =================================

    if command == "/assets":

        send_message(
            chat_id,
            "<b>PRIVE SUPPORTED ASSETS</b>\n\n"
            "USDT\n"
            "USDC\n"
            "BTC\n"
            "ETH\n"
            "SOL\n"
            "TRX\n"
            "BNB"
        )

        return

    # =================================
    # DEPOSIT
    # =================================

    if command in ("/deposit", "📥 deposit"):

        send_message(
            chat_id,
            "<b>PRIVE DEPOSIT</b>\n\n"
            "Select your asset and network "
            "inside the Mini App.",
            webapp_keyboard()
        )

        return

    # =================================
    # WITHDRAW
    # =================================

    if command in ("/withdraw", "📤 withdraw"):

        if user.kyc_status != "verified":

            send_message(
                chat_id,
                "<b>PRIVE ID KYC REQUIRED</b>\n\n"
                "Complete KYC before withdrawal."
            )

            return

        send_message(
            chat_id,
            "Open PRIVE Wallet to continue.",
            webapp_keyboard()
        )

        return

    # =================================
    # SWAP
    # =================================

    if command in ("/swap", "💱 swap"):

        send_message(
            chat_id,
            "<b>PRIVE SWAP</b>\n\n"
            "Open Mini App to continue.",
            webapp_keyboard()
        )

        return

    # =================================
    # ACCOUNT
    # =================================

    if command in ("/account", "👤 account"):

        send_message(
            chat_id,
            "<b>PRIVE ACCOUNT</b>\n\n"
            f"Telegram ID: <code>{tg_id}</code>\n"
            f"KYC: {user.kyc_status}\n"
            f"Status: {user.account_status}",
            webapp_keyboard()
        )

        return

    # =================================
    # TRANSACTIONS
    # =================================

    if command == "/transactions":

        transactions = db.query(
            Transaction
        ).filter_by(
            user_id=user.id
        ).order_by(
            Transaction.id.desc()
        ).limit(10).all()

        if not transactions:

            send_message(
                chat_id,
                "No transactions found."
            )

            return

        lines = [
            "<b>RECENT TRANSACTIONS</b>",
            ""
        ]

        for tx in transactions:

            lines.append(
                f"{tx.transaction_type.upper()} | "
                f"{tx.amount} {tx.asset} | "
                f"{tx.status}"
            )

        send_message(
            chat_id,
            "\n".join(lines)
        )

        return

    # =================================
    # SECURITY / SESSIONS / SETTINGS
    # =================================

    if command in (
        "/security",
        "/sessions",
        "/settings",
        "/apps"
    ):

        send_message(
            chat_id,
            "<b>PRIVE ACCOUNT SECURITY</b>\n\n"
            "Manage account settings through "
            "the official PRIVE Mini App.",
            webapp_keyboard()
        )

        return

    # =================================
    # SUPPORT
    # =================================

    if command in ("/support", "🛟 support"):

        send_message(
            chat_id,
            "<b>PRIVE SUPPORT</b>\n\n"
            "Official support: @privein"
        )

        return

    # =================================
    # HELP
    # =================================

    if command == "/help":

        send_message(
            chat_id,
            "<b>PRIVE WALLET COMMANDS</b>\n\n"
            "/start\n"
            "/balance\n"
            "/assets\n"
            "/transactions\n"
            "/deposit\n"
            "/withdraw\n"
            "/swap\n"
            "/account\n"
            "/security\n"
            "/sessions\n"
            "/apps\n"
            "/settings\n"
            "/support\n"
            "/help"
        )

        return


# =====================================
# WEBHOOK ENDPOINT
# =====================================

@app.route("/webhook", methods=["POST"])
def webhook():

    secret = os.getenv(
        "TELEGRAM_WEBHOOK_SECRET",
        ""
    )

    if secret:

        received = request.headers.get(
            "X-Telegram-Bot-Api-Secret-Token",
            ""
        )

        if received != secret:

            logger.warning(
                "Invalid Telegram webhook secret"
            )

            return jsonify({
                "ok": False
            }), 403

    update = request.get_json(silent=True)

    if not update:

        return jsonify({
            "ok": False
        }), 400

    try:

        update_queue.put_nowait(update)

    except queue.Full:

        logger.error("Telegram update queue full")

        return jsonify({
            "ok": False
        }), 503

    return jsonify({
        "ok": True
    }), 200


# =====================================
# HEALTH CHECK
# =====================================

@app.route("/health", methods=["GET"])
def health():

    try:

        db = SessionLocal()

        db.execute(text("SELECT 1"))

        db.close()

        return jsonify({
            "status": "online",
            "service": "PRIVE Wallet",
            "database": "connected",
            "worker": "running"
        })

    except Exception:

        logger.exception("Health check failed")

        return jsonify({
            "status": "error",
            "database": "disconnected"
        }), 500


# =====================================
# MINI APP HOME
# =====================================

@app.route("/", methods=["GET"])
def home():

    return app.send_static_file("index.html") \
        if os.path.exists(
            os.path.join(
                app.static_folder,
                "index.html"
            )
        ) else (
            "<h2>PRIVE Wallet</h2>"
            "<p>Mini App is loading.</p>"
        )


# =====================================
# API ME
# =====================================

@app.route("/api/me", methods=["GET"])
def api_me():

    init_data = request.headers.get(
        "X-Telegram-Init-Data",
        ""
    )

    telegram_user = verify_telegram_data(
        init_data
    )

    if not telegram_user:

        return jsonify({
            "error": "Unauthorized"
        }), 401

    tg_id = str(telegram_user.get("id"))

    requested_id = request.args.get("tg_id")

    if requested_id != tg_id:

        return jsonify({
            "error": "User mismatch"
        }), 403

    db = SessionLocal()

    try:

        user = db.query(User).filter_by(
            tg_id=tg_id
        ).first()

        if not user:

            return jsonify({
                "error": "User not found"
            }), 404

        balances = get_balances(
            db,
            user.id
        )

        return jsonify({

            "success": True,

            "user": {
                "tg_id": user.tg_id,
                "username": user.username,
                "first_name": user.first_name,
                "prive_id": user.prive_id,
                "kyc_status": user.kyc_status,
                "account_status": user.account_status
            },

            "balances": {
                asset: format(amount, "f")
                for asset, amount in balances.items()
            }

        })

    finally:

        db.close()


# =====================================
# MINI APP ACTION API
# =====================================

@app.route("/api/action", methods=["POST"])
def api_action():

    telegram_user = verify_telegram_data(
        request.headers.get(
            "X-Telegram-Init-Data",
            ""
        )
    )

    if not telegram_user:

        return jsonify({
            "error": "Unauthorized"
        }), 401

    data = request.get_json(silent=True) or {}

    action = data.get("action")

    db = SessionLocal()

    try:

        user = db.query(User).filter_by(
            tg_id=str(telegram_user["id"])
        ).first()

        if not user:

            return jsonify({
                "error": "User not found"
            }), 404

        if user.account_status != "active":

            return jsonify({
                "error": "Account unavailable"
            }), 403

        if action == "deposit":

            return jsonify({
                "success": True,
                "message": (
                    "Select asset and network. "
                    "Deposit provider integration is pending."
                )
            })

        if action == "withdraw":

            if user.kyc_status != "verified":

                return jsonify({
                    "error": "PRIVE ID KYC required"
                }), 403

            return jsonify({
                "success": True,
                "message": (
                    "Withdrawal provider integration is pending."
                )
            })

        if action == "swap":

            return jsonify({
                "success": True,
                "message": (
                    "Live swap integration is pending."
                )
            })

        if action == "support":

            return jsonify({
                "success": True,
                "message": "Contact PRIVE Support",
                "url": "https://t.me/privein"
            })

        return jsonify({
            "error": "Invalid action"
        }), 400

    finally:

        db.close()


# =====================================
# REGISTER TELEGRAM AT STARTUP
# =====================================

register_telegram()


# =====================================
# LOCAL RUN
# =====================================

if __name__ == "__main__":

    app.run(
        host="0.0.0.0",
        port=int(os.getenv("PORT", 5000))
    )
