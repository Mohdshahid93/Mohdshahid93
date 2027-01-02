const tg = window.Telegram && window.Telegram.WebApp;
if (tg) {
  tg.ready();
  tg.expand();
}

const initData = (tg && tg.initData) || "";
const statusLog = document.getElementById("status-log");

function setStatus(msg) {
  if (statusLog) statusLog.textContent = msg;
}

function renderBalances(balances = {}, assets = ["USDT", "USDC", "BTC", "ETH", "SOL", "TRX", "BNB"]) {
  const grid = document.getElementById("balances-grid");
  if (!grid) return;
  grid.innerHTML = "";
  assets.forEach((asset) => {
    const box = document.createElement("div");
    box.className = "asset-box";
    box.innerHTML = `<div class="asset-name">${asset}</div><div class="asset-val">${balances[asset] ?? "0"}</div>`;
    grid.appendChild(box);
  });
}

async function loadProfile() {
  try {
    const res = await fetch("/api/me", {
      headers: { "X-Telegram-Init-Data": initData },
    });
    const data = await res.json();
    if (!res.ok || !data.ok) {
      document.getElementById("auth-hint").textContent = "Open inside Telegram Mini App to authenticate.";
      renderBalances();
      return;
    }
    const u = data.user || {};
    document.getElementById("user-name").textContent = u.first_name || u.username || `User ${u.tg_id}`;
    document.getElementById("kyc-status").textContent = u.kyc_status || "pending";
    document.getElementById("auth-hint").textContent = `Account: ${u.account_status || "active"}`;
    renderBalances(data.balances, data.assets);
  } catch (err) {
    document.getElementById("auth-hint").textContent = "Failed to load profile.";
    renderBalances();
  }
}

async function sendAction(action, extra = {}) {
  setStatus(`Processing ${action}...`);
  try {
    const res = await fetch("/api/action", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-Telegram-Init-Data": initData,
      },
      body: JSON.stringify({ action, ...extra }),
    });
    const data = await res.json();
    if (!res.ok || !data.ok) {
      setStatus(`Error: ${data.error || "request_failed"}`);
      return;
    }
    if (action === "support") {
      setStatus(`Ticket #${data.ticket_id} submitted.`);
      document.getElementById("support-msg").value = "";
    } else {
      setStatus(`${action.toUpperCase()} status: ${data.status}`);
    }
  } catch (err) {
    setStatus("Network error.");
  }
}

document.querySelectorAll("button[data-action]").forEach((btn) => {
  btn.addEventListener("click", () => sendAction(btn.dataset.action));
});

const supportBtn = document.getElementById("send-support");
if (supportBtn) {
  supportBtn.addEventListener("click", () => {
    const message = document.getElementById("support-msg").value.trim();
    sendAction("support", { message });
  });
}

loadProfile();
