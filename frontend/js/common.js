// 공통: API 호출, 상단 바, 서버 상태(키 누락 안내), 포맷 도구
const store = {
  get(k, d = null) { try { return localStorage.getItem(k) ?? d; } catch { return d; } },
  set(k, v) { try { localStorage.setItem(k, v); } catch { /* 저장 불가 환경 */ } },
  del(k) { try { localStorage.removeItem(k); } catch { /* noop */ } },
};

const API_BASE = (window.API_BASE || store.get("apiBase") || "http://localhost:8000").replace(/\/$/, "");

class ApiError extends Error {
  constructor(message, status) { super(message); this.status = status; }
}

async function api(method, path, body) {
  let res;
  try {
    res = await fetch(API_BASE + path, {
      method,
      headers: body ? { "Content-Type": "application/json" } : {},
      body: body ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new ApiError("서버에 연결할 수 없어요. 백엔드가 실행 중인지 확인해 주세요.", 0);
  }
  const data = await res.json().catch(() => ({}));
  // 서버가 준 사용자용 메시지만 보여 준다 (오류 상세는 서버에서 이미 숨김)
  if (!res.ok) throw new ApiError(data.detail || `요청 실패 (${res.status})`, res.status);
  return data;
}

function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

// 아주 작은 마크다운 렌더러: 굵게, 기울임, 목록, 줄바꿈 (HTML 은 먼저 이스케이프)
function md(text) {
  const lines = esc(text || "").split("\n");
  let html = "", list = null;
  const inline = (s) => s
    .replace(/\*\*(.+?)\*\*/g, "<b>$1</b>")
    .replace(/(^|[^*])\*(?!\s)(.+?)\*/g, "$1<em>$2</em>")
    .replace(/(^|\s)_(.+?)_(?=\s|$)/g, "$1<em>$2</em>")
    .replace(/`(.+?)`/g, "<code>$1</code>");
  const close = () => { if (list) { html += `</${list}>`; list = null; } };
  for (const raw of lines) {
    const line = raw.trimEnd();
    let m;
    if ((m = line.match(/^\s*[-•]\s+(.*)/))) {
      if (list !== "ul") { close(); html += "<ul>"; list = "ul"; }
      html += `<li>${inline(m[1])}</li>`;
    } else if ((m = line.match(/^\s*(\d+)\.\s+(.*)/))) {
      if (list !== "ol") { close(); html += `<ol start="${m[1]}">`; list = "ol"; }
      html += `<li>${inline(m[2])}</li>`;
    } else if (line.trim() === "") {
      close();
    } else {
      close();
      html += `<p>${inline(line.replace(/^#+\s*/, ""))}</p>`;
    }
  }
  close();
  return html;
}

const fmt = {
  hm: (s) => (s ? s.slice(11, 16) : "-"),
  md: (s) => (s ? `${Number(s.slice(5, 7))}/${Number(s.slice(8, 10))}` : "-"),
  range: (r) => (r ? `${fmt.md(r[0])} ${fmt.hm(r[0])} ~ ${fmt.hm(r[1])}` : "-"),
  ms: (n) => (n == null ? "" : n >= 1000 ? `${(n / 1000).toFixed(1)}s` : `${n}ms`),
  dt: (s) => (s ? s.replace("T", " ").slice(0, 16) : "-"),
};

const STATUS = {
  ok: "충족", partial: "부분 충족", unknown_weather: "날씨 미확인", fail: "불충족",
};

function toast(msg, kind = "") {
  const el = document.createElement("div");
  el.className = `toast ${kind}`;
  el.innerHTML = msg;
  document.body.appendChild(el);
  setTimeout(() => el.remove(), kind ? 6000 : 3000);
}

function renderHeader(active) {
  const header = document.createElement("header");
  header.className = "top";
  header.innerHTML = `
    <div class="brand">✦ 천체 관측 <span>플래너</span></div>
    <nav>
      <a href="index.html" class="${active === "chat" ? "active" : ""}">대화</a>
      <a href="plans.html" class="${active === "plans" ? "active" : ""}">계획 관리</a>
      <a href="logs.html" class="${active === "logs" ? "active" : ""}">실행 로그</a>
    </nav>
    <div class="health" id="health">서버 확인 중…</div>`;
  document.body.prepend(header);
  const banner = document.createElement("div");
  banner.className = "banner hidden";
  banner.id = "banner";
  header.after(banner);
  checkHealth();
}

async function checkHealth() {
  const el = document.getElementById("health");
  const banner = document.getElementById("banner");
  try {
    const h = await api("GET", "/api/health");
    el.textContent = `모델 ${h.model} · 로깅 Agent ${h.logging_agent.running ? "동작 중" : "꺼짐"}`;
    if (h.missing_keys.length) {
      banner.innerHTML = `⚠ API 키 설정이 필요해요: <b>${h.missing_keys.map(esc).join(", ")}</b> — 서버의 <code>.env</code> 파일에 값을 넣고 다시 실행해 주세요.`;
      banner.classList.remove("hidden");
    }
  } catch (e) {
    el.textContent = "서버 연결 안 됨";
    banner.textContent = `⚠ ${e.message} (API 주소: ${API_BASE})`;
    banner.classList.remove("hidden");
  }
}
