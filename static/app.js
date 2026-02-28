// ── State ────────────────────────────────────────────────────
let reportData = [];
let filteredData = [];
let sortCol = "date";
let sortDir = "desc";
let pollInterval = null;
let timerInterval = null;

// ── Init ─────────────────────────────────────────────────────
document.addEventListener("DOMContentLoaded", async () => {
    await checkStatus();
    await loadReport();
});

// ── Auth / Config check ──────────────────────────────────────
async function checkStatus() {
    const cfgRes = await fetch("/config-status");
    const cfgData = await cfgRes.json();

    if (!cfgData.configured) {
        document.getElementById("setup-banner").style.display = "flex";
        setAuthBadge(false, "Not Configured");
        return;
    }

    const authRes = await fetch("/auth-status");
    const authData = await authRes.json();

    if (authData.authenticated) {
        setAuthBadge(true, authData.user);
        document.getElementById("logout-btn").style.display = "";
        document.getElementById("dashboard").style.display = "block";
    } else {
        document.getElementById("signin-panel").style.display = "flex";
        setAuthBadge(false, "Not signed in");
    }
}

function setAuthBadge(ok, label) {
    const badge = document.getElementById("auth-badge");
    const lbl = document.getElementById("auth-label");
    badge.className = ok ? "badge badge-connected" : "badge badge-disconnected";
    lbl.textContent = label;
}

// ── Device Code Login ────────────────────────────────────────
async function startLogin() {
    const btn = document.getElementById("signin-btn");
    btn.disabled = true;
    btn.textContent = "Starting…";
    document.getElementById("device-code-box").style.display = "none";

    try {
        const res = await fetch("/start-login", { method: "POST" });
        const data = await res.json();
        if (!res.ok) throw new Error(data.error || "Failed to start login");

        // Show device code UI
        const urlEl = document.getElementById("device-url");
        const codeEl = document.getElementById("device-code");
        urlEl.href = data.verification_uri;
        urlEl.textContent = data.verification_uri;
        codeEl.textContent = data.user_code;
        document.getElementById("device-code-box").style.display = "block";

        document.getElementById("signin-title").textContent = "Approve in your browser";
        document.getElementById("signin-desc").textContent = "1. Click the link above  2. Enter the code  3. Click Allow — done!";

        btn.textContent = "Waiting for approval…";

        // Countdown timer
        let secsLeft = data.expires_in || 900;
        timerInterval = setInterval(() => {
            secsLeft--;
            const m = Math.floor(secsLeft / 60), s = secsLeft % 60;
            document.getElementById("device-timer").textContent = `(${m}:${s.toString().padStart(2, "0")} remaining)`;
            if (secsLeft <= 0) clearInterval(timerInterval);
        }, 1000);

        // Poll for completion
        pollInterval = setInterval(pollLoginStatus, 3000);

    } catch (err) {
        btn.disabled = false;
        btn.innerHTML = `<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M15 3h4a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2h-4"/><polyline points="10 17 15 12 10 7"/><line x1="15" y1="12" x2="3" y2="12"/></svg> Sign in with Microsoft`;
        showToast("❌ " + err.message, "error");
    }
}

async function pollLoginStatus() {
    try {
        const res = await fetch("/login-status");
        const data = await res.json();

        if (data.status === "authenticated") {
            clearInterval(pollInterval);
            clearInterval(timerInterval);
            showToast(`✅ Signed in as ${data.user}`, "success");
            location.reload();
        } else if (data.status === "error") {
            clearInterval(pollInterval);
            clearInterval(timerInterval);
            showToast("❌ Login failed: " + data.error, "error");
            document.getElementById("signin-btn").disabled = false;
            document.getElementById("signin-btn").innerHTML = `Sign in with Microsoft`;
        }
    } catch (_) { }
}

// ── Logout ───────────────────────────────────────────────────
async function logout() {
    await fetch("/logout", { method: "POST" });
    location.reload();
}

// ── Sync ─────────────────────────────────────────────────────
async function syncMailbox() {
    const btn = document.getElementById("sync-btn");
    const icon = document.getElementById("sync-icon");
    const lbl = document.getElementById("sync-label");

    btn.disabled = true;
    icon.classList.add("spinning");
    lbl.textContent = "Syncing…";
    showToast("🔄 Scanning your mailbox for invoice emails…", "info");

    try {
        const res = await fetch("/sync", { method: "POST" });
        const data = await res.json();
        if (!res.ok) throw new Error(data.error || "Sync failed");
        document.getElementById("last-synced").textContent = "Last synced: " + new Date().toLocaleTimeString();
        showToast(`✅ Found ${data.count} invoice email${data.count === 1 ? "" : "s"}.`, "success");
        await loadReport();
    } catch (err) {
        showToast("❌ " + (err.message || "Sync failed"), "error");
    } finally {
        btn.disabled = false;
        icon.classList.remove("spinning");
        lbl.textContent = "Sync Mailbox";
    }
}

// ── Load & Render ────────────────────────────────────────────
async function loadReport() {
    try {
        const res = await fetch("/report");
        reportData = await res.json();
        filteredData = [...reportData];
        sortData();
        renderTable();
        updateStats();
    } catch (_) { }
}

function updateStats() {
    const total = reportData.length;
    document.getElementById("stat-total").textContent = total;
    if (total > 0) {
        const sorted = [...reportData].sort((a, b) => parseDate(b.date) - parseDate(a.date));
        document.getElementById("stat-latest").textContent = sorted[0].date || "—";
    } else {
        document.getElementById("stat-latest").textContent = "—";
    }
    const senders = new Set(reportData.map(r => r.from).filter(Boolean));
    document.getElementById("stat-senders").textContent = senders.size;
    const withAtt = reportData.filter(r => r.attachments && r.attachments !== "—").length;
    document.getElementById("stat-attachments").textContent = withAtt;
}

function parseDate(str) {
    if (!str) return 0;
    const p = str.split("-");
    if (p.length === 3) return new Date(`${p[2]}-${p[1]}-${p[0]}`).getTime();
    return new Date(str).getTime() || 0;
}

function renderTable() {
    const tbody = document.getElementById("report-tbody");
    const count = document.getElementById("row-count");
    if (!filteredData || filteredData.length === 0) {
        tbody.innerHTML = `<tr class="empty-row"><td colspan="8">
      <div class="empty-state">
        <div class="empty-icon">📭</div>
        <div>${reportData.length > 0
                ? "No results match your search."
                : 'No data yet — click <strong>Sync Mailbox</strong> to fetch invoice emails'}</div>
      </div></td></tr>`;
        count.textContent = "";
        return;
    }
    tbody.innerHTML = filteredData.map(row => `
    <tr>
      <td><span class="invoice-badge">${esc(row.invoice_number)}</span></td>
      <td title="${esc(row.from)}">${esc(truncate(row.from, 38))}</td>
      <td title="${esc(row.to)}">${esc(truncate(row.to, 38))}</td>
      <td title="${esc(row.cc)}">${esc(truncate(row.cc || "—", 30))}</td>
      <td title="${esc(row.subject)}">${esc(truncate(row.subject, 45))}</td>
      <td>${esc(row.date)}</td>
      <td>${esc(row.time)}</td>
      <td>${renderAttachment(row.attachments)}</td>
    </tr>`).join("");
    count.textContent = `Showing ${filteredData.length} of ${reportData.length} invoice${reportData.length === 1 ? "" : "s"}`;
}

function renderAttachment(att) {
    if (!att || att === "—") return `<span class="attach-none">—</span>`;
    return att.split(";").map(a => a.trim()).filter(Boolean)
        .map(name => `<span class="attach-badge">📎 ${esc(truncate(name, 30))}</span>`).join(" ");
}

function filterTable() {
    const q = document.getElementById("search-input").value.toLowerCase();
    filteredData = q
        ? reportData.filter(row => Object.values(row).some(v => (v || "").toLowerCase().includes(q)))
        : [...reportData];
    sortData();
    renderTable();
}

function sortTable(col) {
    sortDir = (sortCol === col && sortDir === "asc") ? "desc" : "asc";
    sortCol = col;
    document.querySelectorAll(".sort-arrow").forEach(el => el.className = "sort-arrow");
    const th = document.querySelector(`[data-col="${col}"] .sort-arrow`);
    if (th) th.className = `sort-arrow ${sortDir}`;
    sortData();
    renderTable();
}

function sortData() {
    filteredData.sort((a, b) => {
        if (sortCol === "date") return sortDir === "asc" ? parseDate(a.date) - parseDate(b.date) : parseDate(b.date) - parseDate(a.date);
        const va = (a[sortCol] || "").toLowerCase(), vb = (b[sortCol] || "").toLowerCase();
        return sortDir === "asc" ? va.localeCompare(vb) : vb.localeCompare(va);
    });
}

function exportCSV() {
    if (!reportData.length) { showToast("Nothing to export — run a sync first.", "error"); return; }
    window.location.href = "/export";
    showToast("📥 Downloading CSV…", "info");
}

let toastTimer;
function showToast(msg, type = "info") {
    const t = document.getElementById("toast");
    t.textContent = msg;
    t.className = `toast ${type} show`;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { t.className = "toast"; }, 4500);
}

function esc(s) {
    return String(s || "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
}
function truncate(s, n) {
    s = String(s || "");
    return s.length > n ? s.slice(0, n) + "…" : s;
}
