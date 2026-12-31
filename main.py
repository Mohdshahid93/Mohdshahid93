
from flask import Flask, jsonify, render_template_string

app = Flask(__name__)

ASSETS = [
    {"symbol": "USDT", "name": "Tether", "balance": "1250.00"},
    {"symbol": "USDC", "name": "USD Coin", "balance": "320.00"},
    {"symbol": "BTC", "name": "Bitcoin", "balance": "0.0125"},
    {"symbol": "ETH", "name": "Ethereum", "balance": "0.35"},
    {"symbol": "SOL", "name": "Solana", "balance": "4.20"},
    {"symbol": "TRX", "name": "TRON", "balance": "850"},
    {"symbol": "BNB", "name": "BNB", "balance": "0.40"},
]

MINI_APPS = [
    {
        "name": "PRIVE Explore",
        "description": "Explore the PRIVE ecosystem.",
        "status": "Available"
    },
    {
        "name": "PRIVE Pay",
        "description": "Digital payment services.",
        "status": "Coming Soon"
    },
    {
        "name": "PRIVE Mart",
        "description": "Explore digital products and services.",
        "status": "Coming Soon"
    },
    {
        "name": "PRIVE Info",
        "description": "News and ecosystem updates.",
        "status": "Coming Soon"
    }
]

HTML = """
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>PRIVE Wallet</title>
<style>
* {box-sizing:border-box}
body {
 margin:0;
 background:#080d18;
 color:#edf2ff;
 font-family:Arial,sans-serif;
}
header {
 padding:22px;
 background:#101a2b;
 border-bottom:1px solid #25334a;
 display:flex;
 justify-content:space-between;
 align-items:center;
}
.logo {font-size:25px;font-weight:bold;letter-spacing:4px}
.tagline {font-size:10px;color:#8498bb;letter-spacing:2px}
main {max-width:850px;margin:auto;padding:22px}
h2 {font-size:22px}
p {color:#92a1ba;font-size:13px}
.balance {
 background:linear-gradient(135deg,#182b4a,#101a30);
 border:1px solid #34496c;
 border-radius:16px;
 padding:25px;
 margin-top:20px;
}
.balance h1 {font-size:35px;margin:15px 0}
.actions {display:flex;gap:10px;flex-wrap:wrap}
button {
 background:#dce6ff;
 color:#14223e;
 border:0;
 padding:12px 18px;
 border-radius:8px;
 font-weight:bold;
 cursor:pointer;
}
button.secondary {background:#263955;color:white}
.section {margin-top:30px}
.asset,.mini {
 background:#111d30;
 border:1px solid #25354d;
 border-radius:11px;
 padding:16px;
 margin:9px 0;
 display:flex;
 justify-content:space-between;
 align-items:center;
 gap:12px;
}
.asset strong,.mini strong {display:block}
.asset small,.mini small {color:#8799b5}
nav {
 display:flex;
 gap:8px;
 overflow-x:auto;
 margin:25px 0;
}
nav button {white-space:nowrap}
nav button.active {background:#718dff;color:white}
footer {
 text-align:center;
 padding:30px;
 color:#62738f;
 font-size:11px;
}
.hidden {display:none}
.status {font-size:10px;color:#9eafff}
</style>
</head>
<body>

<header>
 <div>
  <div class="logo">PRIVE</div>
  <div class="tagline">A PRIVATE DIGITAL ECOSYSTEM</div>
 </div>
 <span>● Account</span>
</header>

<main>
 <nav>
  <button class="active" onclick="showPage('home',this)">Home</button>
  <button onclick="showPage('apps',this)">Mini Apps</button>
  <button onclick="showPage('assets',this)">Assets</button>
  <button onclick="showPage('account',this)">Account</button>
 </nav>

 <section id="home">
  <p>YOUR DIGITAL ASSETS</p>
  <h2>Welcome to PRIVE</h2>

  <div class="balance">
   <p>Total Wallet Balance</p>
   <h1>Demo Account</h1>
   <p>Sample portfolio — no real funds</p>
   <div class="actions">
    <button onclick="alert('Receive service is not connected yet.')">Receive</button>
    <button class="secondary" onclick="alert('Secure wallet backend required.')">Send</button>
    <button class="secondary" onclick="alert('Swap service coming soon.')">Swap</button>
   </div>
  </div>

  <div class="section">
   <h2>Your Assets</h2>
   <div id="home-assets"></div>
  </div>

  <div class="section">
   <h2>Explore PRIVE</h2>
   <p>Discover services inside the ecosystem.</p>
   <button onclick="showPage('apps',document.querySelectorAll('nav button')[1])">
    Explore Mini Apps
   </button>
  </div>
 </section>

 <section id="assets" class="hidden">
  <h2>Your Assets</h2>
  <p>Manage your digital asset overview.</p>
  <div id="all-assets"></div>
 </section>

 <section id="apps" class="hidden">
  <h2>PRIVE Mini Apps</h2>
  <p>One ecosystem. Multiple experiences.</p>
  <div id="mini-apps"></div>
 </section>

 <section id="account" class="hidden">
  <h2>Account</h2>
  <div class="asset">
   <div>
    <strong>PRIVE User</strong>
    <small>Demo profile</small>
   </div>
  </div>
  <div class="asset">
   <div>
    <strong>Security & Verification</strong>
    <small>Account protection settings</small>
   </div>
  </div>
  <div class="asset">
   <div>
    <strong>Help & Support</strong>
    <small>PRIVE assistance</small>
   </div>
  </div>
 </section>
</main>

<footer>
 PRIVE © 2027<br><br>
 Not public. Not hype. Built on trust.
</footer>

<script>
const assets = {{ assets|tojson }};
const apps = {{ apps|tojson }};

function renderAssets(id) {
 document.getElementById(id).innerHTML = assets.map(a => `
  <div class="asset">
   <div><strong>${a.symbol}</strong><small>${a.name}</small></div>
   <strong>${a.balance}</strong>
  </div>
 `).join('');
}

renderAssets('home-assets');
renderAssets('all-assets');

document.getElementById('mini-apps').innerHTML = apps.map(a => `
 <div class="mini">
  <div>
   <strong>${a.name}</strong>
   <small>${a.description}</small>
  </div>
  <span class="status">${a.status}</span>
 </div>
`).join('');

function showPage(page,button) {
 document.querySelectorAll('main section').forEach(s =>
  s.classList.add('hidden')
 );
 document.getElementById(page).classList.remove('hidden');

 document.querySelectorAll('nav button').forEach(b =>
  b.classList.remove('active')
 );
 button.classList.add('active');
}
</script>

</body>
</html>
"""

@app.route("/")
def home():
    return render_template_string(
        HTML,
        assets=ASSETS,
        apps=MINI_APPS
    )

@app.route("/api/assets")
def get_assets():
    return jsonify(ASSETS)

@app.route("/api/mini-apps")
def get_mini_apps():
    return jsonify(MINI_APPS)

@app.route("/health")
def health():
    return jsonify({"status": "ok", "app": "PRIVE Wallet"})

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=False)
