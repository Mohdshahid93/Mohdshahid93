import os
import time
import hmac
import hashlib
import threading
import requests
from flask import Flask, request, jsonify, Response
import psycopg2
from psycopg2.extras import RealDictCursor
from psycopg2.pool import ThreadedConnectionPool

app = Flask(__name__)

BOT_TOKEN = os.getenv("BOT_TOKEN", "")
DATABASE_URL = os.getenv("DATABASE_URL", "")
ADMIN_ID = int(os.getenv("ADMIN_ID", "7224721473"))
CHANGENOW_API_KEY = os.getenv("CHANGENOW_API_KEY", "")
NOWPAYMENTS_IPN_SECRET = os.getenv("NOWPAYMENTS_IPN_SECRET", "")
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET", "")
SUPPORT_LINK = "https://t.me/privein"

COINS = {
    "btc": "Bitcoin (BTC)",
    "eth": "Ethereum (ETH)",
    "sol": "Solana (SOL)",
    "trx": "Tron (TRX)",
    "bnb": "BNB Chain (BNB)",
}

_pool = None
_pool_lock = threading.Lock()
_price_cache = {"ts": 0.0, "data": {"BTC": 0.0, "ETH": 0.0, "SOL": 0.0, "TRX": 0.0, "BNB": 0.0}}
_swap_sessions = {}

def get_pool():
    global _pool
    if _pool is None and DATABASE_URL:
        with _pool_lock:
            if _pool is None:
                _pool = ThreadedConnectionPool(1, 10, DATABASE_URL, sslmode="require")
    return _pool

def db_exec(sql, params=(), fetch=False, fetchall=False):
    pool = get_pool()
    if not pool:
        return [] if fetchall else None
    conn = pool.getconn()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(sql, params)
            res = None
            if fetchall:
                res = cur.fetchall()
            elif fetch:
                res = cur.fetchone()
        conn.commit()
        return res
    except Exception as e:
        conn.rollback()
        print("db_exec error:", e)
        return [] if fetchall else None
    finally:
        pool.putconn(conn)

def get_live_prices_dict():
    now = time.time()
    if now - _price_cache["ts"] < 60:
        return dict(_price_cache["data"])
    prices = dict(_price_cache["data"])
    pairs = {"BTC": "BTC-USD", "ETH": "ETH-USD", "SOL": "SOL-USD", "TRX": "TRX-USD", "BNB": "BNB-USD"}
    for sym, pair in pairs.items():
        try:
            r = requests.get(f"https://api.coinbase.com/v2/prices/{pair}/spot", timeout=2.5)
            if r.ok:
                prices[sym] = float(r.json()["data"]["amount"])
        except Exception:
            pass
    if any(v > 0 for v in prices.values()):
        _price_cache["ts"] = now
        _price_cache["data"] = prices
    return prices
def tg_post(method, payload):
    if not BOT_TOKEN:
        return None
    try:
        r = requests.post(f"https://api.telegram.org/bot{BOT_TOKEN}/{method}", json=payload, timeout=4)
        return r.json() if r.ok else None
    except Exception as e:
        print("tg_post error:", e)
        return None

def send_msg(chat_id, text, reply_markup=None):
    payload = {"chat_id": chat_id, "text": text, "parse_mode": "HTML", "disable_web_page_preview": True}
    if reply_markup:
        payload["reply_markup"] = reply_markup
    return tg_post("sendMessage", payload)

def edit_msg(chat_id, message_id, text, reply_markup=None):
    payload = {"chat_id": chat_id, "message_id": message_id, "text": text, "parse_mode": "HTML", "disable_web_page_preview": True}
    if reply_markup:
        payload["reply_markup"] = reply_markup
    return tg_post("editMessageText", payload)

def notify_admin(text):
    if ADMIN_ID:
        send_msg(ADMIN_ID, text)

def get_user(tg_id):
    return db_exec("SELECT * FROM users WHERE telegram_id = %s", (tg_id,), fetch=True)

def find_user_any(identifier):
    return db_exec("SELECT * FROM users WHERE prive_id = %s OR CAST(telegram_id AS TEXT) = %s", (identifier, str(identifier)), fetch=True)

def create_user(tg_id, username=None):
    existing = get_user(tg_id)
    if existing:
        return existing, False
    prive_id = f"PRV-{abs(hash(f'{tg_id}:{time.time()}')) % 100000000:08X}"
    db_exec(
        "INSERT INTO users (telegram_id, username, prive_id, balance_usd, status, kyc_status) VALUES (%s,%s,%s,0,'active','Not Started') ON CONFLICT (telegram_id) DO NOTHING",
        (tg_id, username or "", prive_id),
    )
    return get_user(tg_id), True

def set_swap_session(tg_id, to_coin, usd_amount):
    _swap_sessions[tg_id] = {"to_coin": to_coin, "usd_amount": float(usd_amount), "ts": time.time()}

def get_swap_session(tg_id):
    s = _swap_sessions.get(tg_id)
    if s and time.time() - s["ts"] < 900:
        return s
    return None

def clear_swap_session(tg_id):
    _swap_sessions.pop(tg_id, None)

def cn_estimate(from_sym, to_sym, amount):
    if not CHANGENOW_API_KEY:
        return None, "Swap engine unavailable"
    try:
        r = requests.get(
            f"https://api.changenow.io/v1/exchange-amount/{amount}/{from_sym.lower()}_{to_sym.lower()}/",
            params={"api_key": CHANGENOW_API_KEY},
            timeout=4,
        )
        d = r.json() if r.ok else {}
        if "estimatedAmount" in d:
            return float(d["estimatedAmount"]), None
        return None, d.get("message", "Estimate failed")
    except Exception as e:
        return None, str(e)

def cn_create_exchange(from_sym, to_sym, amount, address):
    if not CHANGENOW_API_KEY:
        return None, "Swap engine unavailable"
    try:
        r = requests.post(
            f"https://api.changenow.io/v1/transactions/{CHANGENOW_API_KEY}",
            json={"from": from_sym.lower(), "to": to_sym.lower(), "amount": amount, "address": address},
            timeout=4,
        )
        d = r.json() if r.ok else {}
        if d.get("id") and d.get("payinAddress"):
            return d, None
        return None, d.get("message", "Order creation failed")
    except Exception as e:
        return None, str(e)

def cn_get_status(ex_id):
    if not CHANGENOW_API_KEY:
        return None, "Swap engine unavailable"
    try:
        r = requests.get(f"https://api.changenow.io/v1/transactions/{ex_id}/{CHANGENOW_API_KEY}", timeout=4)
        return (r.json(), None) if r.ok else (None, "Status check failed")
    except Exception as e:
        return None, str(e)

def get_or_create_permanent_address(tg_id, coin_code):
    row = db_exec("SELECT address FROM deposit_addresses WHERE telegram_id = %s AND coin = %s", (tg_id, coin_code), fetch=True)
    if row and row.get("address"):
        return row["address"], None
    return None, "Deposit address provisioning pending. Contact @privein."

def kb_guest():
    return {"keyboard": [[{"text": "Create ID"}, {"text": "Support"}]], "resize_keyboard": True}

def kb_member():
    return {"keyboard": [[{"text": "Balance"}, {"text": "Swap"}], [{"text": "Deposit"}, {"text": "Withdraw"}], [{"text": "Account"}, {"text": "Support"}]], "resize_keyboard": True}

def kb_wallet_inline():
    return {"inline_keyboard": [[{"text": "↗ Check All on Mini App", "web_app": {"url": "https://mohdshahid93-1.onrender.com"}}], [{"text": "Withdraw", "callback_data": "wl:withdraw"}]]}

def kb_deposit_networks():
    return {"inline_keyboard": [[{"text": "BTC", "callback_data": "net:btc"}, {"text": "ETH", "callback_data": "net:eth"}, {"text": "SOL", "callback_data": "net:sol"}], [{"text": "TRX", "callback_data": "net:trx"}, {"text": "BNB", "callback_data": "net:bnb"}]]}

def kb_swap_coins():
    return {"inline_keyboard": [[{"text": "BTC", "callback_data": "sw:BTC"}, {"text": "ETH", "callback_data": "sw:ETH"}, {"text": "SOL", "callback_data": "sw:SOL"}], [{"text": "TRX", "callback_data": "sw:TRX"}, {"text": "BNB", "callback_data": "sw:BNB"}]]}

def format_wallet_card(user):
    prices = get_live_prices_dict()
    bal = float(user.get("balance_usd") or 0.0)
    lines = [f"◆ <b>PRIVE Wallet</b> · <code>{user['prive_id']}</code>", f"▸ <b>USDT Balance:</b> ${bal:,.2f}"]
    for sym in ("BTC", "ETH", "SOL", "TRX", "BNB"):
        lines.append(f"▸ {sym}: ${prices.get(sym, 0.0):,.2f}")
    return "\n".join(lines)

def handle_start(chat_id, tg_id):
    user = get_user(tg_id)
    if user:
        send_msg(chat_id, format_wallet_card(user), kb_member())
    else:
        send_msg(chat_id, "◆ <b>Welcome to PRIVE</b>\n\nTap <b>Create ID</b> to activate your account.", kb_guest())
@app.route("/health")
def health():
    db_ok = bool(db_exec("SELECT 1 AS ok", fetch=True))
    return jsonify({"status": "ok" if db_ok else "degraded", "db": "postgres" if db_ok else "down", "engine": bool(CHANGENOW_API_KEY)})

@app.route("/api/me")
def api_me():
    tg_id = request.args.get("tg_id", "").strip()
    if not tg_id.isdigit():
        return jsonify({"ok": False, "error": "invalid tg_id"}), 400
    user = get_user(int(tg_id))
    if not user:
        return jsonify({"ok": False, "prive_id": "Guest", "status": "Guest", "kyc_status": "Not Started", "balance_usd": 0.0, "usdt_balance": 0.0, "holdings": {}, "history": [], "prices": get_live_prices_dict()})
    swaps = db_exec("SELECT id, to_coin, amount_usd, status, created_at FROM swaps WHERE telegram_id = %s ORDER BY id DESC LIMIT 10", (int(tg_id),), fetchall=True) or []
    history = [{"type": "Swap", "title": f"${float(s['amount_usd'] or 0):.2f} → {s['to_coin']}", "sub": s["id"], "status": s["status"]} for s in swaps]
    bal = float(user.get("balance_usd") or 0.0)
    return jsonify({"ok": True, "prive_id": user["prive_id"], "status": str(user["status"]).title(), "kyc_status": user["kyc_status"], "balance_usd": bal, "usdt_balance": bal, "holdings": {"BTC": 0, "ETH": 0, "SOL": 0, "TRX": 0, "BNB": 0}, "history": history, "prices": get_live_prices_dict()})

@app.route("/ipn", methods=["POST"])
def nowpayments_ipn():
    raw = request.get_data()
    sig = request.headers.get("x-nowpayments-sig", "")
    if NOWPAYMENTS_IPN_SECRET:
        expected = hmac.new(NOWPAYMENTS_IPN_SECRET.encode(), raw, hashlib.sha512).hexdigest()
        if not hmac.compare_digest(sig, expected):
            return jsonify({"ok": False}), 403
    data = request.get_json(silent=True) or {}
    if data.get("payment_status") in ("finished", "confirmed") and data.get("order_id"):
        def _credit():
            try:
                parts = str(data["order_id"]).split("-")
                if len(parts) >= 2 and parts[1].isdigit():
                    tg_id = int(parts[1])
                    amt = float(data.get("price_amount") or 0)
                    if amt > 0:
                        db_exec("UPDATE users SET balance_usd = COALESCE(balance_usd, 0) + %s WHERE telegram_id = %s", (amt, tg_id))
            except Exception as e:
                print("ipn error:", e)
        threading.Thread(target=_credit, daemon=True).start()
    return jsonify({"ok": True}), 200

@app.route("/")
def mini_app():
    html = """<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=390,initial-scale=1,maximum-scale=1">
<title>PWallet</title><script src="https://telegram.org/js/telegram-web-app.js"></script>
<style>body{margin:0;background:#090d16;color:#f3f6fc;font-family:system-ui,-apple-system,sans-serif}.wrap{max-width:390px;margin:0 auto;padding:16px}.top{display:flex;justify-content:space-between;align-items:center}.pill{background:#121a2b;border:1px solid #22304d;padding:6px 12px;border-radius:999px;font-size:12px}.card{background:#101726;border:1px solid #1d2a44;border-radius:18px;padding:18px;margin-top:14px}.bal{font-size:38px;font-weight:700;margin:6px 0}.sub{color:#8fa0bd;font-size:13px}.grid{display:grid;grid-template-columns:repeat(3,1fr);gap:10px;margin-top:14px}.btn{background:#152036;border:1px solid #243659;color:#fff;padding:12px;border-radius:12px;font-weight:600;cursor:pointer}.btn.pri{background:#4c7dff;border-color:#4c7dff}.row{display:flex;justify-content:space-between;padding:10px 0;border-bottom:1px solid #1a253c}.nav{position:fixed;left:0;right:0;bottom:10px;max-width:390px;margin:0 auto;display:grid;grid-template-columns:repeat(5,1fr);background:#101726;border:1px solid #22304d;border-radius:20px;padding:6px}.nav button{background:none;border:none;color:#8fa0bd;padding:8px 4px;font-size:12px;cursor:pointer}.nav button.act{background:#1a2640;color:#fff;border-radius:14px}</style></head><body>
<div class="wrap"><div class="top"><div><b>◆ PRIVE</b></div><div class="pill" id="statusBadge">Connecting</div></div>
<div class="card"><div class="sub">Total Portfolio Balance</div><div class="bal" id="balance">$0.00</div><div class="sub" id="priveId">ID: Loading...</div>
<div class="grid"><button class="btn pri" onclick="go('deposit')">Deposit</button><button class="btn" onclick="go('swap')">Swap</button><button class="btn" onclick="location.href='https://t.me/privein'">Support</button></div></div>
<div class="card" id="tab-home"><div style="font-weight:600;margin-bottom:8px">Your Assets</div><div id="homeAssets" class="sub">Loading...</div></div>
<div class="card" id="tab-deposit" style="display:none"><b>Deposit</b><p class="sub">Open PRIVE bot → Deposit to copy your permanent address.</p></div>
<div class="card" id="tab-swap" style="display:none"><b>Swap</b><p class="sub">Use PRIVE bot → Swap for balance check &amp; instant quotes.</p></div>
<div class="card" id="tab-history" style="display:none"><b>History</b><div id="histList" class="sub">No swaps yet.</div></div>
<div class="card" id="tab-account" style="display:none"><div class="row"><span>ID</span><b id="accId">-</b></div><div class="row"><span>Status</span><b id="accStatus">-</b></div><div class="row"><span>KYC</span><b id="accKyc">-</b></div></div></div>
<div class="nav"><button class="act" id="n-home" onclick="go('home')">Home</button><button id="n-deposit" onclick="go('deposit')">Deposit</button><button id="n-swap" onclick="go('swap')">Swap</button><button id="n-history" onclick="go('history')">History</button><button id="n-account" onclick="go('account')">Account</button></div>
<script>
function go(t){['home','deposit','swap','history','account'].forEach(x=>{document.getElementById('tab-'+x).style.display=x===t?'block':'none';document.getElementById('n-'+x).classList.toggle('act',x===t);});}
const tg=window.Telegram&&window.Telegram.WebApp;if(tg){tg.ready();tg.expand();}
const urlParams=new URLSearchParams(window.location.search);
const tgId=(tg&&tg.initDataUnsafe&&tg.initDataUnsafe.user&&tg.initDataUnsafe.user.id)||urlParams.get('tg_id')||'';
fetch('/api/me?tg_id='+encodeURIComponent(tgId)).then(async r=>{const d=await r.json();if(!r.ok)throw new Error('HTTP '+r.status);return d;}).then(d=>{
  document.getElementById('priveId').innerText='ID: '+(d.prive_id||'Guest');document.getElementById('accId').innerText=d.prive_id||'-';
  document.getElementById('accStatus').innerText=d.status||'-';document.getElementById('accKyc').innerText=d.kyc_status||'-';
  document.getElementById('balance').innerText='$'+Number(d.balance_usd||0).toLocaleString(undefined,{minimumFractionDigits:2,maximumFractionDigits:2});
  document.getElementById('statusBadge').innerText=d.ok?'● Live':'Guest';
  const p=d.prices||{},h=d.holdings||{},usdt=Number(d.usdt_balance||0);
  let aHtml='<div class="row"><div><b>USDT</b><div class="sub">Tether USD</div></div><div><b>'+usdt.toFixed(2)+'</b><div class="sub">$'+usdt.toFixed(2)+'</div></div></div>';
  ['BTC','ETH','SOL','TRX','BNB'].forEach(k=>{const q=Number(h[k]||0),u=q*Number(p[k]||0);aHtml+='<div class="row"><div><b>'+k+'</b><div class="sub">Spot Asset</div></div><div><b>'+q.toFixed(k==='TRX'?2:4)+'</b><div class="sub">$'+u.toFixed(2)+'</div></div></div>';});
  document.getElementById('homeAssets').innerHTML=aHtml;
  const hist=d.history||[];if(hist.length){document.getElementById('histList').innerHTML=hist.map(i=>'<div class="row"><div><b>'+i.type+' · '+i.title+'</b><div class="sub">'+i.sub+'</div></div><div class="sub">'+i.status+'</div></div>').join('');}
}).catch(err=>{document.getElementById('statusBadge').innerText=err.message||'Offline';document.getElementById('priveId').innerText='ID: Retry';document.getElementById('homeAssets').innerText='Could not load assets.';});
</script></body></html>"""
    return Response(html, mimetype="text/html")

def process_update(update):
    try:
        if "callback_query" in update:
            cb = update["callback_query"]
            cb_id, data = cb.get("id"), cb.get("data", "")
            msg = cb.get("message") or {}
            chat_id, message_id = (msg.get("chat") or {}).get("id"), msg.get("message_id")
            tg_id = (cb.get("from") or {}).get("id")
            tg_post("answerCallbackQuery", {"callback_query_id": cb_id})
            if data == "wl:withdraw" and chat_id and message_id:
                edit_msg(chat_id, message_id, "◆ <b>Withdraw</b>\n\n▸ Payout integration coming next.", kb_wallet_inline())
            elif data == "dep:back" and chat_id and message_id:
                edit_msg(chat_id, message_id, "◆ <b>Deposit Funds</b>\n\nSelect a coin &amp; network:", kb_deposit_networks())
            elif data.startswith("net:") and chat_id and message_id and tg_id:
                coin_code = data.split(":")[1]
                addr, err = get_or_create_permanent_address(tg_id, coin_code)
                body = f"◆ <b>{COINS.get(coin_code, coin_code.upper())} Deposit Address</b>\n\n<code>{addr}</code>" if addr else f"◆ <b>Unavailable</b>\n\n▸ {err}"
                edit_msg(chat_id, message_id, body, {"inline_keyboard": [[{"text": "← Back", "callback_data": "dep:back"}]]})
            elif data == "sw:back" and chat_id and message_id and tg_id:
                clear_swap_session(tg_id)
                edit_msg(chat_id, message_id, "◆ <b>PRIVE Swap</b>\n\nSelect pair (USDT TRC20 → Crypto):", kb_swap_coins())
            elif data.startswith("sw:") and chat_id and message_id and tg_id:
                sym = data.split(":")[1]
                clear_swap_session(tg_id)
                bal = float((get_user(tg_id) or {}).get("balance_usd") or 0.0)
                edit_msg(chat_id, message_id, f"◆ <b>Swap · USDT → {sym}</b>\n\n▸ Available: ${bal:,.2f}", {"inline_keyboard": [[{"text": "$10", "callback_data": f"swgo:{sym}:10"}, {"text": "$25", "callback_data": f"swgo:{sym}:25"}], [{"text": "$50", "callback_data": f"swgo:{sym}:50"}, {"text": "$100", "callback_data": f"swgo:{sym}:100"}], [{"text": "← Back", "callback_data": "sw:back"}]]})
            elif data.startswith("swgo:") and chat_id and message_id and tg_id:
                _, sym, amt_str = data.split(":")
                usd_amt = float(amt_str)
                bal = float((get_user(tg_id) or {}).get("balance_usd") or 0.0)
                if bal < usd_amt:
                    edit_msg(chat_id, message_id, f"◆ <b>Insufficient Balance</b>\n\n▸ Required: ${usd_amt:,.2f}\n▸ Available: ${bal:,.2f}", {"inline_keyboard": [[{"text": "Deposit", "callback_data": "dep:back"}, {"text": "← Back", "callback_data": "sw:back"}]]})
                    return
                est, err = cn_estimate("USDT", sym, usd_amt)
                if err or not est:
                    edit_msg(chat_id, message_id, f"◆ <b>Swap Unavailable</b>\n\n▸ {err or 'Try again.'}", {"inline_keyboard": [[{"text": "← Back", "callback_data": "sw:back"}]]})
                else:
                    set_swap_session(tg_id, sym, usd_amt)
                    edit_msg(chat_id, message_id, f"◆ <b>Swap · USDT → {sym}</b>\n\n▸ Est. Receive: ~{est:.6f} {sym}\n\n<i>Paste receiving address:</i>", {"inline_keyboard": [[{"text": "✕ Cancel", "callback_data": "sw:back"}]]})
            elif data.startswith("swst:") and chat_id and message_id:
                ex_id = data.split(":")[1]
                st, err = cn_get_status(ex_id)
                body = f"◆ <b>Swap Status</b>\n\n▸ Order: <code>{ex_id}</code>\n▸ Status: <b>{st.get('status','unknown').upper()}</b>" if st else f"◆ <b>Status Unavailable</b>\n\n▸ {err}"
                edit_msg(chat_id, message_id, body, {"inline_keyboard": [[{"text": "↻ Refresh", "callback_data": f"swst:{ex_id}"}], [{"text": "← Back", "callback_data": "sw:back"}]]})
            return

        msg = update.get("message") or {}
        chat_id, text = (msg.get("chat") or {}).get("id"), (msg.get("text") or "").strip()
        tg_user = msg.get("from") or {}
        tg_id = tg_user.get("id")
        if not chat_id or not tg_id:
            return
        if text == "/start":
            clear_swap_session(tg_id)
            handle_start(chat_id, tg_id)
        elif text == "Create ID":
            user, is_new = create_user(tg_id, tg_user.get("username"))
            if is_new:
                notify_admin(f"◆ <b>NEW USER</b>\n\n▸ ID: <code>{user['prive_id']}</code>\n▸ TG: <code>{tg_id}</code>")
            send_msg(chat_id, f"◆ <b>PRIVE ID Activated</b>\n\n▸ ID: <code>{user['prive_id']}</code>", kb_member())
        elif text == "Support":
            send_msg(chat_id, f"◆ <b>PRIVE Support</b>\n\n▸ <a href=\"{SUPPORT_LINK}\">@privein</a>", kb_member() if get_user(tg_id) else kb_guest())
        elif text == "Balance":
            user = get_user(tg_id)
            send_msg(chat_id, format_wallet_card(user), kb_wallet_inline()) if user else handle_start(chat_id, tg_id)
        elif text == "Account":
            user = get_user(tg_id)
            send_msg(chat_id, f"◆ <b>My Account</b>\n\n▸ ID: <code>{user['prive_id']}</code>\n▸ Status: {user['status'].title()}\n▸ KYC: {user['kyc_status']}", kb_member()) if user else handle_start(chat_id, tg_id)
        elif text == "Deposit":
            send_msg(chat_id, "◆ <b>Deposit Funds</b>\n\nSelect a coin &amp; network:", kb_deposit_networks())
        elif text == "Swap":
            send_msg(chat_id, "◆ <b>PRIVE Swap</b>\n\nSelect pair (USDT TRC20 → Crypto):", kb_swap_coins())
        elif text == "Withdraw":
            send_msg(chat_id, "◆ <b>Withdraw</b>\n\n▸ Payout integration coming next.", kb_member())
        elif text.startswith("/credit ") and tg_id == ADMIN_ID:
            parts = text.split()
            if len(parts) == 3:
                target = find_user_any(parts[1])
                try:
                    amt = float(parts[2])
                    if target:
                        db_exec("UPDATE users SET balance_usd = COALESCE(balance_usd,0)+%s WHERE telegram_id=%s", (amt, target["telegram_id"]))
                        send_msg(chat_id, f"◆ Credited +${amt:,.2f} to <code>{target['prive_id']}</code>", kb_member())
                except ValueError:
                    pass
        else:
            sess = get_swap_session(tg_id)
            if sess:
                if len(text) < 18 or " " in text:
                    send_msg(chat_id, f"◆ <b>Invalid Address</b>\n\n▸ Please paste a valid <b>{sess['to_coin']}</b> receiving address.", {"inline_keyboard": [[{"text": "✕ Cancel", "callback_data": "sw:back"}]]})
                else:
                    clear_swap_session(tg_id)
                    ex, err = cn_create_exchange("USDT", sess["to_coin"], sess["usd_amount"], text)
                    if err or not ex:
                        send_msg(chat_id, f"◆ <b>Swap Failed</b>\n\n▸ {err}", kb_member())
                    else:
                        send_msg(chat_id, f"◆ <b>Order Created</b>\n\n▸ ID: <code>{ex['id']}</code>\n▸ Send To: <code>{ex['payinAddress']}</code>", {"inline_keyboard": [[{"text": "↻ Check Status", "callback_data": f"swst:{ex['id']}"}]]})
            else:
                send_msg(chat_id, "◆ Use the menu buttons below.", kb_member() if get_user(tg_id) else kb_guest())
    except Exception as e:
        print("process_update error:", e)

@app.route("/webhook", methods=["POST"])
def webhook():
    if WEBHOOK_SECRET and request.headers.get("X-Telegram-Bot-Api-Secret-Token", "") != WEBHOOK_SECRET:
        return jsonify({"ok": False}), 403
    update = request.get_json(silent=True) or {}
    threading.Thread(target=process_update, args=(update,), daemon=True).start()
    return jsonify({"ok": True}), 200
