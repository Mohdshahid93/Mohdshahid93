import os
from flask import Flask, jsonify, render_template, request
from sqlalchemy.exc import IntegrityError

from config import Config
from database import SessionLocal, init_db
from models import SupportTicket, TelegramUpdate
from security import verify_telegram_data
from telegram import main_menu_keyboard, send_message
from wallet import get_balances, get_or_create_user

app = Flask(__name__)
app.config["SECRET_KEY"] = Config.SECRET_KEY

init_db()


@app.get("/health")
def health():
    return jsonify({"status": "ok", "service": "prive-wallet"}), 200


@app.get("/")
def index():
    return render_template(
        "index.html",
        bot_username=Config.BOT_USERNAME,
        support_username=Config.SUPPORT_USERNAME,
        banner_path=Config.WELCOME_BANNER_PATH,
    )


def handle_telegram_update(db, update):
    message = update.get("message") or update.get("edited_message")
    if not message:
        return

    chat = message.get("chat") or {}
    sender = message.get("from") or {}
    chat_id = chat.get("id")
    tg_id = sender.get("id") or chat_id
    if not chat_id or not tg_id:
        return

    text = (message.get("text") or "").strip()
    user = get_or_create_user(
        db,
        tg_id=tg_id,
        username=sender.get("username"),
        first_name=sender.get("first_name"),
    )
    returning = not getattr(user, "_is_new", False)

    if text.startswith("/start"):
        greeting = "Welcome back to <b>PRIVE Wallet</b>!" if returning else "Welcome to <b>PRIVE Wallet</b>!"
        send_message(
            chat_id,
            f"{greeting}\nTap <b>Open PRIVE Wallet</b> below to manage your assets.",
            reply_markup=main_menu_keyboard(),
        )
    elif text in ("/balance", "💰 Balance"):
        balances = get_balances(db, tg_id)
        lines = [f"• <b>{k}</b>: {v}" for k, v in balances.items()]
        send_message(chat_id, "<b>Your Balances</b>\n" + "\n".join(lines), reply_markup=main_menu_keyboard())
    elif text in ("/assets", "📊 Assets"):
        send_message(
            chat_id,
            "<b>Supported Assets</b>\n" + ", ".join(Config.ASSETS),
            reply_markup=main_menu_keyboard(),
        )
    elif text in ("/deposit", "📥 Deposit"):
        send_message(
            chat_id,
            "<b>Deposit</b>\nOpen PRIVE Wallet to request a deposit address from your provider.",
            reply_markup=main_menu_keyboard(),
        )
    elif text in ("/withdraw", "📤 Withdraw"):
        send_message(
            chat_id,
            "<b>Withdraw</b>\nOpen PRIVE Wallet to submit a withdrawal request.",
            reply_markup=main_menu_keyboard(),
        )
    elif text in ("/security", "🔐 Security"):
        send_message(
            chat_id,
            f"<b>Security Status</b>\nAccount: {user.account_status}\nKYC: {user.kyc_status}",
            reply_markup=main_menu_keyboard(),
        )
    elif text in ("/support", "💬 Support", "/help"):
        send_message(
            chat_id,
            f"<b>Support</b>\nContact @{Config.SUPPORT_USERNAME} or use Support inside the Mini App.",
            reply_markup=main_menu_keyboard(),
        )
    else:
        send_message(
            chat_id,
            "Use the menu buttons or open <b>PRIVE Wallet</b>.",
            reply_markup=main_menu_keyboard(),
        )


def process_update(update):
    update_id = update.get("update_id")
    if update_id is None:
        return

    db = SessionLocal()
    try:
        existing = db.query(TelegramUpdate).filter_by(update_id=update_id).first()
        if existing and existing.processed:
            return

        if not existing:
            existing = TelegramUpdate(update_id=update_id, processed=False)
            db.add(existing)
            try:
                db.commit()
            except IntegrityError:
                db.rollback()
                existing = db.query(TelegramUpdate).filter_by(update_id=update_id).first()
                if existing and existing.processed:
                    return

        handle_telegram_update(db, update)

        existing = db.query(TelegramUpdate).filter_by(update_id=update_id).first()
        if existing:
            existing.processed = True
            db.commit()
    finally:
        db.close()


@app.post("/webhook")
def webhook():
    if Config.TELEGRAM_WEBHOOK_SECRET:
        header_secret = request.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
        if header_secret != Config.TELEGRAM_WEBHOOK_SECRET:
            return jsonify({"ok": False, "error": "unauthorized"}), 401

    update = request.get_json(silent=True) or {}
    process_update(update)
    return jsonify({"ok": True}), 200


def _current_user_from_request():
    init_data = request.headers.get("X-Telegram-Init-Data") or (request.get_json(silent=True) or {}).get("init_data", "")
    return verify_telegram_data(init_data)


@app.get("/api/me")
def api_me():
    tg_user = _current_user_from_request()
    if not tg_user:
        return jsonify({"ok": False, "error": "unauthorized"}), 401

    db = SessionLocal()
    try:
        user = get_or_create_user(
            db,
            tg_id=tg_user["id"],
            username=tg_user.get("username"),
            first_name=tg_user.get("first_name"),
        )
        balances = get_balances(db, tg_user["id"])
        return jsonify(
            {
                "ok": True,
                "user": {
                    "tg_id": user.tg_id,
                    "username": user.username,
                    "first_name": user.first_name,
                    "account_status": user.account_status,
                    "kyc_status": user.kyc_status,
                },
                "balances": balances,
                "assets": Config.ASSETS,
            }
        ), 200
    finally:
        db.close()


@app.post("/api/action")
def api_action():
    tg_user = _current_user_from_request()
    if not tg_user:
        return jsonify({"ok": False, "error": "unauthorized"}), 401

    payload = request.get_json(silent=True) or {}
    action = (payload.get("action") or "").strip().lower()

    db = SessionLocal()
    try:
        get_or_create_user(
            db,
            tg_id=tg_user["id"],
            username=tg_user.get("username"),
            first_name=tg_user.get("first_name"),
        )
        if action == "support":
            msg = (payload.get("message") or "").strip()
            if not msg:
                return jsonify({"ok": False, "error": "message_required"}), 400
            ticket = SupportTicket(tg_id=str(tg_user["id"]), message=msg)
            db.add(ticket)
            db.commit()
            return jsonify({"ok": True, "ticket_id": ticket.id}), 200

        if action in ("deposit", "withdraw", "swap"):
            return jsonify({"ok": True, "action": action, "status": "queued_with_provider"}), 200

        return jsonify({"ok": False, "error": "unsupported_action"}), 400
    finally:
        db.close()


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)
