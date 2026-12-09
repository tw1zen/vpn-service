// VPN Service — панель управления
const $ = (sel) => document.querySelector(sel);
let state = {
  token: localStorage.getItem("vpn_token") || "",
  user: null,
};

async function api(path, opts = {}) {
  const headers = { "Content-Type": "application/json" };
  if (state.token) headers["Authorization"] = "Bearer " + state.token;
  const res = await fetch(path, {
    method: opts.method || "GET",
    headers,
    body: opts.body ? JSON.stringify(opts.body) : undefined,
  });
  let data = {};
  try { data = await res.json(); } catch (e) {}
  if (!res.ok) throw new Error(data.detail || data.error || ("HTTP " + res.status));
  return data;
}

function showAuth() {
  $("#auth").classList.remove("hidden");
  $("#dashboard").classList.add("hidden");
  $("#logout").classList.add("hidden");
  $("#who").textContent = "";
}

function showDashboard(user) {
  $("#auth").classList.add("hidden");
  $("#dashboard").classList.remove("hidden");
  $("#logout").classList.remove("hidden");
  $("#who").textContent = user.email + " (" + user.role + ")";
  loadPeers();
  if (user.role === "admin") loadAdmin();
  else $("#admin-card").style.display = "none";
}

async function bootstrap() {
  if (!state.token) { showAuth(); return; }
  try {
    const me = await api("/api/me");
    state.user = me;
    showDashboard(me);
  } catch (e) {
    state.token = "";
    localStorage.removeItem("vpn_token");
    showAuth();
  }
}

// ---------- Авторизация ----------

$("#login-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  $("#auth-error").textContent = "";
  try {
    const data = await api("/api/auth/login", {
      method: "POST",
      body: { email: $("#login-email").value, password: $("#login-password").value },
    });
    state.token = data.access_token;
    localStorage.setItem("vpn_token", state.token);
    state.user = data.user;
    showDashboard(data.user);
  } catch (err) {
    $("#auth-error").textContent = err.message;
  }
});

$("#register-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  $("#auth-error").textContent = "";
  try {
    const data = await api("/api/auth/register", {
      method: "POST",
      body: { email: $("#reg-email").value, password: $("#reg-password").value },
    });
    state.token = data.access_token;
    localStorage.setItem("vpn_token", state.token);
    state.user = data.user;
    showDashboard(data.user);
  } catch (err) {
    $("#auth-error").textContent = err.message;
  }
});

$("#logout").addEventListener("click", async () => {
  try { await api("/api/auth/logout", { method: "POST" }); } catch (e) {}
  state.token = "";
  localStorage.removeItem("vpn_token");
  showAuth();
});

// ---------- Пиры ----------

async function loadPeers() {
  const data = await api("/api/peers");
  const ul = $("#peers");
  ul.innerHTML = "";
  if (!data.peers.length) {
    ul.innerHTML = "<li class='meta'>Пока нет конфигов. Создай первый!</li>";
    return;
  }
  for (const p of data.peers) {
    const li = document.createElement("li");
    li.className = "peer";
    const status = p.enabled ? "<span class='badge on'>включён</span>" : "<span class='badge off'>выключен</span>";
    li.innerHTML = `
      <div>
        <strong>${escapeHtml(p.name)}</strong> ${status}
        <div class="meta">${escapeHtml(p.allowed_ips)} · RX ${(p.rx_bytes/1024).toFixed(1)} КБ · TX ${(p.tx_bytes/1024).toFixed(1)} КБ</div>
      </div>
      <div class="row">
        <button data-show="${p.id}" class="secondary">Конфиг</button>
        <button data-del="${p.id}" class="danger">Удалить</button>
      </div>`;
    ul.appendChild(li);
  }
  ul.querySelectorAll("[data-show]").forEach((b) =>
    b.addEventListener("click", () => openConfig(b.dataset.show)));
  ul.querySelectorAll("[data-del]").forEach((b) =>
    b.addEventListener("click", () => removePeer(b.dataset.del)));
}

async function removePeer(id) {
  if (!confirm("Удалить конфиг?")) return;
  await api("/api/peers/" + id, { method: "DELETE" });
  loadPeers();
}

async function openConfig(id) {
  const data = await api("/api/peers/" + id);
  $("#config-text").textContent = data.config;
  $("#config-dialog").showModal();
}

$("#create-peer").addEventListener("click", async () => {
  const name = $("#peer-name").value.trim() || "device";
  try {
    const data = await api("/api/peers", { method: "POST", body: { name } });
    $("#peer-name").value = "";
    $("#config-text").textContent = data.config;
    $("#config-dialog").showModal();
    loadPeers();
  } catch (err) {
    alert(err.message);
  }
});

$("#copy-config").addEventListener("click", async () => {
  await navigator.clipboard.writeText($("#config-text").textContent);
  $("#copy-config").textContent = "✅ Скопировано";
  setTimeout(() => $("#copy-config").textContent = "📋 Копировать", 1500);
});

$("#download-config").addEventListener("click", () => {
  const blob = new Blob([$("#config-text").textContent], { type: "text/plain" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = "vpn.conf";
  a.click();
  URL.revokeObjectURL(a.href);
});

$("#close-dialog").addEventListener("click", () => $("#config-dialog").close());

// ---------- Админ ----------

async function loadAdmin() {
  $("#admin-card").style.display = "";
  const stats = await api("/api/admin/stats");
  $("#admin-stats").textContent =
    `Пользователей: ${stats.users} · Пиров: ${stats.peers} (активных ${stats.peers_enabled}) · Сессий: ${stats.sessions} · Режим: ${stats.mode}`;
  const data = await api("/api/admin/users");
  const ul = $("#admin-users");
  ul.innerHTML = "";
  for (const u of data.users) {
    const li = document.createElement("li");
    li.className = "peer";
    li.innerHTML = `
      <div><strong>${escapeHtml(u.email)}</strong>
      <div class="meta">роль: ${u.role}, telegram: ${u.telegram_id || "—"}</div></div>
      <span class="badge ${u.is_active ? "on" : "off"}">${u.is_active ? "активен" : "выкл"}</span>`;
    ul.appendChild(li);
  }
}

function escapeHtml(s) {
  return String(s).replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[c]));
}

bootstrap();
