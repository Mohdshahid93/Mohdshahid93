
import os
import logging
import requests

from flask import Flask, request, jsonify, render_template_string

app = Flask(__name__)
logging.basicConfig(level=logging.INFO)

BOT_TOKEN = os.getenv("BOT_TOKEN", "")
APP_URL = os.getenv("APP_URL", "").rstrip("/")
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET", "")

TELEGRAM_API = f"https://api.telegram.org/bot{BOT_TOKEN}/"

ASSETS = [
    {"name": "USDT", "network": "TRC20 / ERC20 / BEP20", "balance": "0.00"},
    {"name": "USDC", "network": "Multi-network", "balance": "0.00"},
    {"name": "BTC", "network": "Bitcoin", "balance": "0.00"},
    {"name": "ETH", "network": "Ethereum", "balance": "0.00"},
    {"name": "SOL", "network": "Solana", "balance": "0.00"},
    {"name": "TRX", "network": "Tron", "balance": "0.00"},
    {"name": "BNB", "network": "BNB Chain", "balance": "0.00"},
]

MINI_APPS = [
    {"name": "PRIVE Pay", "status": "Coming Soon"},
    {"name": "PRIVE Info", "status": "Coming Soon"},
    {"name": "PRIVE Mart", "status": "Coming Soon"},
]


HTML = """
<!DOCTYPE html>
<html>
<head>
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>PRIVE Wallet</title>
<script src="https://telegram.org/js/telegram-web-app.js"></script>
<style>
* { box-sizing: border-box; }
body {
    margin: 0;
    background: #080d19;
    color: #ffffff;
    font-family: Arial, sans-serif;
}
header {
    padding: 25px 20px;
    border-bottom: 1px solid #1b2940;
}
.logo {
    font-size: 25px;
    font-weight: bold;
    letter-spacing: 5px;
    color: #78aaff;
}
.tagline {
    color: #8492a9;
    font-size: 12px;
    margin-top: 7px;
}
.container { padding: 20px; }
.card {
    background: #111c30;
    border: 1px solid #22334e;
    border-radius: 15px;
    padding: 18px;
    margin-bottom: 15px;
}
h2 { font-size: 19px; }
.small { color: #8492a9; font-size: 12px; }
.balance { font-size: 29px; margin: 12px 0; }
button {
    background: #234d86;
    color: white;
    border: 0;
    padding: 12px 17px;
    border-radius: 9px;
    font-weight: bold;
}
.nav {
    display: flex;
    position: fixed;
    bottom: 0;
    left: 0;
    right: 0;
    background: #101a2b;
    border-top: 1px solid #22334e;
    justify-content: space-around;
    padding: 15px 3px;
}
.nav button {
    background: transparent;
    color: #9baac1;
    padding: 8px;
    font-size: 12px;
}
.nav button.active { color: #78aaff; }
.page { display: none; }
.page.active { display: block; }
.item {
    display: flex;
    justify-content: space-between;
    padding: 15px 0;
    border-bottom: 1px solid #22334e;
}
</style>
</head>
<body>

<header>
    <div class="logo">PRIVE</div>
    <div class="tagline">A Private Digital Ecosystem</div>
</header>

<div class="container">

<section id="home" class="page active">
    <div class="card">
        <div class="small">TOTAL WALLET BALANCE</div>
        <div class="balance">$0.00</div>
        <div class="small">Your private digital wallet</div>
    </div>

    <div class="card">
        <h2>Welcome to PRIVE</h2>
        <p class="small">
        One private ecosystem for your digital assets
        and connected applications.
        </p>
    </div>

    <div class="card">
        <h2>Wallet Services</h2>
        <p class="small">Deposit and withdrawal services are not active yet.</p>
    </div>
</section>

<section id="assets" class="page">
    <h2>Your Assets</h2>
    <div id="assetList"></div>
</section>

<section id="apps" class="page">
    <h2>PRIVE Mini Apps</h2>
    <div id="appList"></div>
</section>

<section id="account" class="page">
    <div class="card">
        <h2>Account</h2>
        <p class="small">Your PRIVE account information</p>
        <p>Telegram-linked account</p>
        <p class="small">Account security features coming soon.</p>
    </div>
</section>

</div>

<nav class="nav">
    <button class="active" onclick="showPage('home',this)">Home</button>
    <button onclick="showPage('assets',this)">Assets</button>
    <button onclick="showPage('apps',this)">Mini Apps</button>
    <button onclick="showPage('account',this)">Account</button>
</nav>

<script>
const tg = window.Telegram.WebApp;
tg.ready();
tg.expand();

function showPage(id, btn) {
    document.querySelectorAll('.page').forEach(p =>
        p.classList.remove('active')
    );
    document.getElementById(id).classList.add('active');

    document.querySelectorAll('.nav button').forEach(b =>
        b.classList.remove('active')
    );
    btn.classList.add('active');
}

fetch('/api/assets')
.then(r => r.json())
.then(data => {
    document.getElementById('assetList').innerHTML =
    data.map(a => `
        <div class="card">
            <div class="item">
                <strong>${a.name}</strong>
                <strong>${a.balance}</strong>
            </div>
            <div class="small">${a.network}</div>
        </div>
    `).join('');
});

fetch('/api/mini-apps')
.then(r => r.json())
.then(data => {
    document.getElementById('appList').innerHTML =
    data.map(a => `
        <div class="card">
            <strong>${a.name}</strong>
            <p class="small">${a.status}</p>
        </div>
    `).join('');
});
</script>

</body>
</html>
"""


@app.route("/")
def home():
    return render_template_string(HTML)


@app.route("/health")
def health():
    return jsonify({"status": "online", "project": "PRIVE Wallet"})


@app.route("/api/assets")
def get_assets():
    return jsonify(ASSETS)


@app.route("/api/mini-apps")
def get_mini_apps():
    return jsonify(MINI_APPS)


def telegram_call(method, payload):
    try:
        response = requests.post(
            TELEGRAM_API + method,
            json=payload,
            timeout=15
        )
        response.raise_for_status()
        return response.json()
    except Exception:
        logging.exception("Telegram API error: %s", method)
        return None


def send_message(chat_id, message, keyboard=None):
    payload = {
        "chat_id": chat_id,
        "text": message,
        "parse_mode": "HTML"
    }

    if keyboard:
        payload["reply_markup"] = keyboard

    return telegram_call("sendMessage", payload)


@app.route("/telegram/webhook", methods=["POST"])
def telegram_webhook():

    if not WEBHOOK_SECRET:
        return "Webhook secret missing", 500

    secret = request.headers.get(
        "X-Telegram-Bot-Api-Secret-Token", ""
    )

    if secret != WEBHOOK_SECRET:
        return "Unauthorized", 403

    update = request.get_json(silent=True) or {}
    message = update.get("message", {})

    chat = message.get("chat", {})
    chat_id = chat.get("id")
    text = message.get("text", "")

    if not chat_id:
        return jsonify({"ok": True})

    if text.startswith("/start"):
        keyboard = {
            "inline_keyboard": [[
                {
                    "text": "Open PRIVE Wallet",
                    "web_app": {"url": APP_URL}
                }
            ]]
        }

        send_message(
            chat_id,
            "Welcome to <b>PRIVE Wallet</b>.\n\n"
            "Your private digital ecosystem starts here.",
            keyboard
        )

    elif text.startswith("/help"):
        send_message(
            chat_id,
            "<b>PRIVE Wallet Help</b>\n\n"
            "/start - Open PRIVE Wallet\n"
            "/help - Show help"
        )

    else:
        send_message(
            chat_id,
            "Welcome to PRIVE. Type /start to open your wallet."
        )

    return jsonify({"ok": True})


def configure_telegram():
    if not BOT_TOKEN or not APP_URL or not WEBHOOK_SECRET:
        logging.warning("Telegram setup skipped: environment variables missing")
        return

    result = telegram_call("setWebhook", {
        "url": APP_URL + "/telegram/webhook",
        "secret_token": WEBHOOK_SECRET,
        "drop_pending_updates": False
    })

    logging.info("Webhook setup result: %s", result)

    telegram_call("setChatMenuButton", {
        "menu_button": {
            "type": "web_app",
            "text": "PRIVE Wallet",
            "web_app": {"url": APP_URL}
        }
    })


# Runs when Gunicorn imports this file
configure_telegram()


if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 10000))
    )
