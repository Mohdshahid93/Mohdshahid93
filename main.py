import os
import hmac
import hashlib
import json
import logging
import requests
from flask import Flask, request, jsonify, render_template_string, abort

app = Flask(__name__)
logging.basicConfig(level=logging.INFO)
log = logging.getLogger("prive")

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
APP_URL = os.getenv("APP_URL", "").strip().rstrip("/")
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET", "").strip()

ASSETS = [
    {"symbol": "USDT", "name": "Tether", "balance": "0.00"},
    {"symbol": "USDC", "name": "USD Coin", "balance": "0.00"},
    {"symbol": "BTC", "name": "Bitcoin", "balance": "0.00000000"},
    {"symbol": "ETH", "name": "Ethereum", "balance": "0.00000000"},
    {"symbol": "SOL", "name": "Solana", "balance": "0.00"},
    {"symbol": "TRX", "name": "TRON", "balance": "0.00"},
    {"symbol": "BNB", "name": "BNB", "balance": "0.00000000"},
]

MINI_APPS = [
    {"name": "PRIVE Explore", "description": "Explore services in the PRIVE ecosystem.", "status": "Available"},
    {"name": "PRIVE Pay", "description": "Connected payment experiences.", "status": "Coming soon"},
    {"name": "PRIVE Mart", "description": "Discover digital products and services.", "status": "Coming soon"},
    {"name": "PRIVE Info", "description": "Announcements and ecosystem updates.", "status": "Coming soon"},
]


def telegram_api(method, payload):
    if not BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN is missing from environment variables")
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/{method}"
    response = requests.post(url, json=payload, timeout=20)
    response.raise_for_status()
    data = response.json()
    if not data.get("ok"):
        raise RuntimeError(f"Telegram API error: {data}")
    return data.get("result")


def send_message(chat_id, text, reply_markup=None):
    payload = {"chat_id": chat_id, "text": text, "parse_mode": "HTML"}
    if reply_markup:
        payload["reply_markup"] = reply_markup
    return telegram_api("sendMessage", payload)


def main_keyboard():
    rows = [
        [{"text": "👛 Open PRIVE Wallet", "web_app": {"url": APP_URL}}],
        [{"text": "ℹ️ Help", "callback_data": "help"}],
    ]
    return {"inline_keyboard": rows}


def configure_telegram():
    if not BOT_TOKEN or not APP_URL or not WEBHOOK_SECRET:
        log.warning("Bot setup skipped: BOT_TOKEN, APP_URL and WEBHOOK_SECRET are required.")
        return
    webhook_url = f"{APP_URL}/telegram/webhook"
    try:
        telegram_api("setWebhook", {
            "url": webhook_url,
            "secret_token": WEBHOOK_SECRET,
            "allowed_updates": ["message", "callback_query"],
            "drop_pending_updates": False
        })
        telegram_api("setChatMenuButton", {
            "menu_button": {
                "type": "web_app",
                "text": "Open Wallet",
                "web_app": {"url": APP_URL}
            }
        })
        log.info("Telegram webhook configured for %s", webhook_url)
    except Exception:
        log.exception("Could not configure Telegram webhook")


HTML = r"""
<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="theme-color" content="#080d18">
<title>PRIVE Wallet</title>
<script src="https://telegram.org/js/telegram-web-app.js"></script>
<style>
*{box-sizing:border-box}body{margin:0;background:#080d18;color:#edf2ff;font-family:Arial,sans-serif}
header{padding:22px 20px;border-bottom:1px solid #22314a;background:#101a2b}
.logo{font-size:24px;font-weight:800;letter-spacing:4px}.tag{font-size:9px;letter-spacing:2px;color:#8fa4c7;margin-top:4px}
main{max-width:720px;margin:auto;padding:22px 18px}.eyebrow{font-size:10px;letter-spacing:2px;color:#8398bb}
h1{font-size:25px;margin:9px 0}.muted{color:#91a0b8;font-size:13px}
.card{background:linear-gradient(130deg,#182b4a,#101b30);border:1px solid #34496c;border-radius:15px;padding:22px;margin:20px 0}
.balance{font-size:28px;font-weight:700;margin:13px 0}.actions{display:flex;gap:9px;flex-wrap:wrap}
button{border:0;border-radius:8px;padding:11px 15px;background:#dce6ff;color:#172440;font-weight:700}
button.alt{background:#263955;color:#edf2ff}.row{display:flex;justify-content:space-between;align-items:center;padding:15px;border:1px solid #24344b;background:#101c2e;border-radius:10px;margin:8px 0}
small{display:block;color:#91a0b8;margin-top:4px}.tabs{display:flex;gap:7px;overflow:auto;margin:20px 0}
.tabs button{white-space:nowrap}.tabs .selected{background:#718dff;color:white}.hide{display:none}
.notice{font-size:11px;color:#d9c58e;margin-top:14px;line-height:1.5}
</style></head>
<body>
<header><div class="logo">PRIVE</div><div class="tag">A PRIVATE DIGITAL ECOSYSTEM</div></header>
<main>
<div class="tabs">
<button class="selected" onclick="page('home',this)">Home</button>
<button onclick="page('assets',this)">Assets</button>
<button onclick="page('apps',this)">Mini Apps</button>
<button onclick="page('account',this)">Account</button>
</div>
<section id="home">
<div class="eyebrow">YOUR DIGITAL ASSETS</div><h1>Welcome to PRIVE</h1><p class="muted">Your digital assets, organised in one place.</p>
<div class="card"><div class="muted">Wallet balance</div><div class="balance">Demo mode</div><div class="muted">Real balances are not connected yet.</div>
<div class="actions" style="margin-top:20px"><button onclick="alert('Deposit service is not enabled yet.')">Receive</button><button class="alt" onclick="alert('Withdrawals are not enabled yet.')">Send</button><button class="alt" onclick="alert('Swap is coming soon.')">Swap</button></div></div>
<h3>Your assets</h3><div id="home-assets"></div>
</section>
<section id="assets" class="hide"><h1>Assets</h1><p class="muted">Supported asset list. Balances are placeholders.</p><div id="all-assets"></div></section>
<section id="apps" class="hide"><h1>PRIVE Mini Apps</h1><p class="muted">Explore experiences inside the PRIVE ecosystem.</p><div id="mini-apps"></div></section>
<section id="account" class="hide"><h1>Account</h1><div class="row"><div><b>Telegram account</b><small id="tg-user">Checking Telegram session…</small></div></div><div class="row"><div><b>Security & verification</b><small>Backend verification setup required</small></div></div><div class="notice">Never share your Telegram login code, wallet seed phrase or private keys.</div></section>
</main>
<script>
const tg=window.Telegram?.WebApp;
if(tg){tg.ready();tg.expand();}
const assets={{ assets|tojson }};
const apps={{ apps|tojson }};
function renderAssets(id){document.getElementById(id).innerHTML=assets.map(a=>`<div class="row"><div><b>${a.symbol}</b><small>${a.name}</small></div><b>${a.balance}</b></div>`).join('')}
renderAssets('home-assets');renderAssets('all-assets');
document.getElementById('mini-apps').innerHTML=apps.map(a=>`<div class="row"><div><b>${a.name}</b><small>${a.description}</small></div><small>${a.status}</small></div>`).join('');
const u=tg?.initDataUnsafe?.user;
document.getElementById('tg-user').textContent=u?`${u.first_name||''} ${u.last_name||''} · @${u.username||'no username'}`:'Open this page from @privewalletbot';
function page(id,btn){document.querySelectorAll('main section').forEach(x=>x.classList.add('hide'));document.getElementById(id).classList.remove('hide');document.querySelectorAll('.tabs button').forEach(x=>x.classList.remove('selected'));btn.classList.add('selected')}
</script></body></html>
"""


@app.route("/")
def home():
    return render_template_string(HTML, assets=ASSETS, apps=MINI_APPS)


@app.route("/health")
def health():
    return jsonify({"status": "ok", "service": "PRIVE Wallet", "bot_configured": bool(BOT_TOKEN)})


@app.route("/api/assets")
def get_assets():
    return jsonify(ASSETS)


@app.route("/api/mini-apps")
def get_mini_apps():
    return jsonify(MINI_APPS)


@app.route("/telegram/webhook", methods=["POST"])
def telegram_webhook():
    if not WEBHOOK_SECRET:
        abort(503)
    supplied = request.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
    if not hmac.compare_digest(supplied, WEBHOOK_SECRET):
        abort(403)

    update = request.get_json(silent=True) or {}
    try:
        if "message" in update:
            message = update["message"]
            chat_id = message["chat"]["id"]
            text = (message.get("text") or "").strip().lower()
            if text.startswith("/start"):
                send_message(
                    chat_id,
                    "👋 <b>Welcome to PRIVE Wallet</b>\n\nYour private digital ecosystem. Open the Mini App to explore your wallet interface.",
                    main_keyboard()
                )
            elif text.startswith("/help"):
                send_message(chat_id, "Available commands:\n/start - Open PRIVE Wallet\n/help - Show help", main_keyboard())
            else:
                send_message(chat_id, "Use the button below to open PRIVE Wallet.", main_keyboard())

        elif "callback_query" in update:
            callback = update["callback_query"]
            telegram_api("answerCallbackQuery", {"callback_query_id": callback["id"]})
            if callback.get("message"):
                send_message(callback["message"]["chat"]["id"], "Open PRIVE Wallet using the button below.", main_keyboard())
    except Exception:
        log.exception("Failed to process Telegram update")
    return jsonify({"ok": True})


# Gunicorn se start hone par webhook auto-set karne ke liye
configure_telegram()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "5000")), debug=False)
