// 공통: API 호출, 상단 바, 아이콘, 알림, 밤 리본, 포맷 도구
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
  if (!res.ok) throw new ApiError(data.detail || `요청 실패 (${res.status})`, res.status);   // 서버가 준 사용자용 메시지만
  return data;
}

function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

// 작은 마크다운 렌더러 (HTML 은 먼저 이스케이프)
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
  day: (s) => { if (!s) return "-"; const d = new Date(s + "T12:00"); return `${d.getMonth() + 1}월 ${d.getDate()}일 (${"일월화수목금토"[d.getDay()]})`; },
  add: (s, min) => {   // "YYYY-MM-DDTHH:MM" + 분
    const d = new Date(s);
    d.setMinutes(d.getMinutes() + min);
    const p = (n) => String(n).padStart(2, "0");
    return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}`;
  },
};

const STATUS = { ok: "충족", partial: "부분 충족", unknown_weather: "날씨 미확인", fail: "불충족" };
const GOAL = { milky_way: "은하수", meteor: "유성우", stars: "별 관측", moon_ok: "달빛 무관 관측" };

// ------------------------------------------------------------------ 선 아이콘 (이모지 대신)
const ICON_PATHS = {
  home: '<path d="M3 11l9-7 9 7"/><path d="M5 10v10h14V10"/>',
  chat: '<path d="M4 5h16v11H9l-5 4z"/>',
  plan: '<rect x="4" y="5" width="16" height="15" rx="2"/><path d="M4 10h16M9 3v4M15 3v4"/>',
  log: '<path d="M4 12h3l2-6 4 12 2-6h5"/>',
  moon: '<path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z"/>',
  dusk: '<path d="M4 18h16M7 14a5 5 0 0 1 10 0"/><path d="M12 4v3M5 8l2 2M19 8l-2 2"/>',
  cloud: '<path d="M7 18h10a4 4 0 0 0 0-8 6 6 0 0 0-11.5 1.5A3.3 3.3 0 0 0 7 18z"/>',
  car: '<path d="M5 16h14M6 16l1.5-5h9L18 16"/><circle cx="8" cy="17.5" r="1.5"/><circle cx="16" cy="17.5" r="1.5"/>',
  pin: '<path d="M12 21s-6-5.5-6-11a6 6 0 0 1 12 0c0 5.5-6 11-6 11z"/><circle cx="12" cy="10" r="2"/>',
  clock: '<circle cx="12" cy="12" r="8"/><path d="M12 8v4l3 2"/>',
  cal: '<rect x="4" y="5" width="16" height="15" rx="2"/><path d="M4 10h16"/>',
  star: '<path d="M12 3l2.5 6.2L21 10l-5 4.3L17.5 21 12 17.6 6.5 21 8 14.3 3 10l6.5-.8z"/>',
  down: '<path d="M6 9l6 6 6-6"/>',
  arrow: '<path d="M5 12h14M13 6l6 6-6 6"/>',
  spark: '<path d="M12 3v6M12 15v6M3 12h6M15 12h6"/>',
  sat: '<path d="M7 7l4 4M13 13l4 4"/><rect x="9" y="9" width="6" height="6" rx="1" transform="rotate(45 12 12)"/><path d="M4 20a6 6 0 0 1 6-6"/>',
  loc: '<circle cx="12" cy="12" r="3"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3"/><circle cx="12" cy="12" r="7"/>',
  scope: '<path d="M4 15l11-6 2 4-11 6z"/><path d="M15 9l3-1.5 1.5 3L17 12"/><path d="M8 17l-2 4M10 16l2 5"/>',
  reply: '<path d="M9 7l-5 5 5 5"/><path d="M4 12h10a6 6 0 0 1 6 6"/>',
  back: '<path d="M5 16h14M6 16l1.5-5h9L18 16"/><path d="M3 9l3-3 3 3"/>',
};
function icon(name, cls = "") {
  return `<svg class="ic ${cls}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICON_PATHS[name] || ""}</svg>`;
}

// ------------------------------------------------------------------ 알림: 화면 오른쪽 위에 고정
function toast(msg, kind = "") {
  let box = document.getElementById("toasts");
  if (!box) {
    box = document.createElement("div");
    box.id = "toasts";
    box.setAttribute("role", "status");
    box.setAttribute("aria-live", "polite");
    document.body.appendChild(box);
  }
  const el = document.createElement("div");
  el.className = `toast ${kind}`;
  el.innerHTML = msg;
  box.appendChild(el);
  setTimeout(() => el.remove(), kind ? 6500 : 3500);
}

// ------------------------------------------------------------------ 밤 리본 (17:00 ~ 다음날 07:00)
// dark: [s, e] · moon: [[s, e]] · observe: [s, e] · hours: [[iso, state]] · marks: [{at, label, cls}]
function nightRibbon({ night, dark, moon = [], observe = null, hours = null, marks = [], legend = true }) {
  if (!night) return "";
  const t0 = new Date(`${night}T17:00`).getTime();
  const span = 14 * 3600e3;
  const pct = (s) => Math.max(0, Math.min(100, ((new Date(s).getTime() - t0) / span) * 100));
  const bar = (s, e, cls, extra = "") => `<span class="${cls}" style="left:${pct(s)}%;width:${Math.max(0.6, pct(e) - pct(s))}%"${extra}></span>`;
  let skyRow = "";
  if (hours && hours.length) {
    const cells = Array(14).fill("");
    for (const [at, st] of hours) {
      const h = Number(at.slice(11, 13));
      const i = h >= 17 ? h - 17 : h + 7;
      if (i >= 0 && i < 14) cells[i] = st;
    }
    skyRow = `<div class="rb-row"><span class="rb-label">하늘</span><div class="rb-track sky">${cells.map((c) => `<span class="rb-cell ${c}" title="${c || "예보 없음"}"></span>`).join("")}</div></div>`;
  }
  const twilight = dark
    ? bar(`${night}T17:00`, dark[0], "rb-twi", ` title="해 진 뒤 박명 ~${fmt.hm(dark[0])}"`)
      + `<span class="rb-twi" style="left:${pct(dark[1])}%;right:0" title="새벽 박명 ${fmt.hm(dark[1])}~"></span>`
    : "";
  const nightRow = `<div class="rb-row"><span class="rb-label">밤</span><div class="rb-track">
      ${twilight}
      ${moon.map(([s, e]) => bar(s, e, "rb-moon", ` title="달 ${fmt.hm(s)}~${fmt.hm(e)}"`)).join("")}
      ${observe ? bar(observe[0], observe[1], "rb-obs", ` title="관측 ${fmt.hm(observe[0])}~${fmt.hm(observe[1])}"`) : ""}
      ${marks.map((m) => `<span class="rb-mark ${m.cls || ""}" style="left:${pct(m.at)}%" title="${esc(m.label)} ${fmt.hm(m.at)}"></span>`).join("")}
    </div></div>`;
  const ticks = ["18", "20", "22", "00", "02", "04", "06"].map((t) => `<span>${t}</span>`).join("");
  const lg = legend ? `<div class="rb-legend"><span><i style="background:var(--gold)"></i>관측</span>
      <span><i style="background:repeating-linear-gradient(135deg,rgba(235,240,255,.5) 0 2px,transparent 2px 5px)"></i>달</span>
      ${hours ? `<span><i style="background:#6fcf97"></i>맑음</span><span><i style="background:#e9c46a"></i>구름많음</span><span><i style="background:#7f8aa8"></i>흐림</span>` : ""}
      ${marks.length ? `<span><i style="background:#fff;width:2px"></i>철수</span><span><i style="background:var(--sky);width:2px"></i>출발</span>` : ""}</div>` : "";
  return `<div class="ribbon">${skyRow}${nightRow}<div class="rb-axis"><span></span><div class="ticks">${ticks}</div></div>${lg}</div>`;
}

// ------------------------------------------------------------------ 볼거리 목록 (get_sky_targets 결과)
const KIND_LABEL = { planet: "행성", deep_sky: "성단·성운", constellation: "별자리", star: "밝은 별", moon: "달" };
const shortName = (n) => n.replace(/\s*\(.*?\)\s*/g, " ").trim();      // "플레이아데스 성단 (M45, 좀생이별)" -> "플레이아데스 성단"
function targetList(targets, { max = 6, title = "볼거리", sub = "이 시간대에 높이 뜨는 천체 · 천체 위치 계산", compact = false } = {}) {
  if (!targets || !targets.length) return "";
  const thumb = (t) => (typeof skyThumb === "function" ? skyThumb(t) : "<i></i>");
  const rows = targets.slice(0, max).map((t) => compact
    ? `<div class="tg tg-c ${esc(t.kind)}" title="${esc(t.name)} — ${esc(t.note || "")}">
        ${thumb(t)}<div class="nm">${esc(shortName(t.name))}</div><span class="how">${esc(t.how)}</span>
        <div class="when">${fmt.hm(t.best_at)} · ${esc(t.dir)} ${t.alt}°</div></div>`
    : `<div class="tg ${esc(t.kind)}" title="${esc(KIND_LABEL[t.kind] || "")}${t.constellation ? " · " + esc(t.constellation) : ""}">
        ${thumb(t)}
        <div class="nm">${esc(t.name)}</div>
        <div class="when">${fmt.hm(t.best_at)} · ${esc(t.dir)} ${t.alt}°</div>
        <div class="nt"><span class="how">${esc(t.how)}</span>${esc(t.note || "")}</div>
      </div>`).join("");
  return `<div class="targets"><div class="tg-head">${icon("scope")}${esc(title)}<span>${esc(sub)}</span></div><div class="tg-list${compact ? " compact" : ""}">${rows}</div></div>`;
}

// 사진이 크게 들어가는 볼거리 카드 (홈 갤러리)
function targetCards(targets, max = 9) {
  if (!targets || !targets.length) return "";
  return `<div class="tgallery">${targets.slice(0, max).map((t) => `
    <article class="tcard ${esc(t.kind)}${t.id ? " clickable" : ""}"${t.id ? ` data-id="${esc(t.id)}" role="button" tabindex="0"` : ""}>
      ${typeof skyThumb === "function" ? skyThumb(t, "big") : ""}
      <div class="tc-body">
        <div class="tc-k">${esc(KIND_LABEL[t.kind] || "")}<span class="how">${esc(t.how)}</span></div>
        <h4>${esc(shortName(t.name))}</h4>
        <div class="tc-when mono">${fmt.hm(t.best_at)} · ${esc(t.dir)}쪽 ${t.alt}°</div>
        <p>${esc(t.note || "")}</p>
      </div></article>`).join("")}</div>`;
}

// ------------------------------------------------------------------ 일정표: 출발 → 도착 → 관측 → 철수 → 귀가
// p: {origin, site, observe:[s,e], travel, leave_by, depart_at, return_at, return_estimated}
function tripSteps(p) {
  const t = p.travel || {};
  const [os, oe] = p.observe || [];
  if (!os) return [];
  const steps = [];
  const depart = p.depart_at || t.depart_by || (t.arrive_at && t.go_min ? fmt.add(t.arrive_at, -t.go_min) : null);
  const arrive = t.arrive_at || (depart && t.go_min ? fmt.add(depart, t.go_min) : null);
  const leave = p.leave_by && p.leave_by < oe ? p.leave_by : oe;
  const back = t.back_min || (p.origin ? t.go_min : null);
  const ret = p.return_at || (back ? fmt.add(leave, back) : null);
  if (p.origin && depart) steps.push({ k: "출발", at: depart, place: p.origin.name, sub: t.depart_by && !p.depart_at ? "늦어도 이때까지" : t.go_min ? `이동 ${t.go_min}분` : "", cls: "go" });
  steps.push({ k: "도착", at: arrive || os, place: p.site.name, sub: arrive ? (arrive < os ? `관측까지 ${Math.round((new Date(os) - new Date(arrive)) / 60000)}분 여유` : "") : "관측 시작에 맞춰", cls: "arrive" });
  steps.push({ k: "관측", at: os, end: oe, place: p.site.name, sub: `${Math.round((new Date(oe) - new Date(os)) / 60000)}분`, cls: "obs" });
  steps.push({ k: "철수", at: leave, place: p.site.name, sub: p.leave_by && p.leave_by <= oe ? "귀가 시각에 맞춘 철수 시한" : "", cls: "leave" });
  if (p.origin && ret) steps.push({ k: "귀가", at: ret, place: p.origin.name, sub: `이동 ${back ?? "?"}분${p.return_estimated || !t.back_min ? " · 추정" : ""}`, cls: "home" });
  return steps;
}
function itinerary(p) {
  const steps = tripSteps(p);
  if (!steps.length) return "";
  return `<ol class="trip">${steps.map((s) => `<li class="${s.cls}"><div class="tk">${s.k}</div>
      <div class="tt mono">${fmt.hm(s.at)}${s.end ? `<span>–</span>${fmt.hm(s.end)}` : ""}</div>
      <div class="tp">${esc(s.place || "")}</div>${s.sub ? `<div class="ts">${esc(s.sub)}</div>` : ""}</li>`).join("")}</ol>`;
}

// ------------------------------------------------------------------ 대화 상자 (브라우저 기본 confirm/prompt 대신)
// modal({title, body, confirmText, danger, wide, onOpen(root), onConfirm(root) -> false 면 닫지 않음}) -> Promise<boolean>
function modal({ title, body = "", confirmText = "확인", cancelText = "취소", danger = false, wide = false, onOpen, onConfirm }) {
  return new Promise((resolve) => {
    const prev = document.activeElement;
    const wrap = document.createElement("div");
    wrap.className = "modal-wrap";
    wrap.innerHTML = `<div class="modal ${wide ? "wide" : ""}" role="dialog" aria-modal="true" aria-labelledby="modal-title">
        <div class="modal-head"><h3 id="modal-title">${title}</h3><button class="quiet sm x" aria-label="닫기">✕</button></div>
        <div class="modal-body">${body}</div>
        <div class="modal-foot">${cancelText ? `<button class="quiet" data-act="cancel">${cancelText}</button>` : ""}
          <button class="${danger ? "danger solid" : "gold"}" data-act="ok">${confirmText}</button></div></div>`;
    document.body.appendChild(wrap);
    requestAnimationFrame(() => wrap.classList.add("on"));
    const close = (v) => {
      wrap.classList.remove("on");
      setTimeout(() => wrap.remove(), 180);
      document.removeEventListener("keydown", onKey);
      if (prev && prev.focus) prev.focus();
      resolve(v);
    };
    const onKey = (e) => { if (e.key === "Escape") close(false); };
    document.addEventListener("keydown", onKey);
    wrap.addEventListener("mousedown", (e) => { if (e.target === wrap) close(false); });
    wrap.querySelector(".x").onclick = () => close(false);
    const cancel = wrap.querySelector('[data-act="cancel"]');
    if (cancel) cancel.onclick = () => close(false);
    const ok = wrap.querySelector('[data-act="ok"]');
    ok.onclick = async () => {
      if (onConfirm) {
        ok.disabled = true;
        const r = await onConfirm(wrap);
        ok.disabled = false;
        if (r === false) return;
      }
      close(true);
    };
    if (onOpen) onOpen(wrap);
    (wrap.querySelector("input, textarea") || ok).focus();
  });
}
const confirmDialog = (title, text, confirmText = "삭제", danger = true) =>
  modal({ title, body: `<p class="modal-text">${text}</p>`, confirmText, danger });

// 달 모양 (illumination 0~1, waxing: 오른쪽이 밝음)
function moonGlyph(illum, waxing = true) {
  const r = 10, k = Math.max(0, Math.min(1, illum));
  const rx = Math.abs(1 - 2 * k) * r;                     // 명암 경계 타원의 가로 반지름
  const lit = waxing ? 1 : 0;                              // 밝은 반원 쪽 (1=오른쪽)
  const sweepTerm = (k < 0.5) === waxing ? 0 : 1;
  const d = `M12 ${12 - r} A${r} ${r} 0 0 ${lit} 12 ${12 + r} A${rx} ${r} 0 0 ${sweepTerm} 12 ${12 - r}Z`;
  return `<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="${r}" fill="#1a2550" stroke="rgba(230,235,250,.35)" stroke-width=".8"/>`
    + `<path d="${d}" fill="#f1efe4"/></svg>`;
}

// 브라우저 위치 -> {name: "내 위치 (구 동)", lat, lon, address}
async function myLocation() {
  if (!navigator.geolocation) throw new Error("이 브라우저는 위치 정보를 지원하지 않아요");
  const pos = await new Promise((ok, no) => navigator.geolocation.getCurrentPosition(ok, () => no(new Error("위치 권한이 없어 현재 위치를 가져오지 못했어요")),
    { timeout: 10000, maximumAge: 600000 }));
  const lat = Number(pos.coords.latitude.toFixed(5)), lon = Number(pos.coords.longitude.toFixed(5));
  let name = "내 위치", address = null;
  try { const r = await api("GET", `/api/geo/region?lat=${lat}&lon=${lon}`); name = `내 위치 (${r.name})`; address = r.full; } catch { /* 좌표만 */ }
  return { name, lat, lon, address };
}

// ------------------------------------------------------------------ 기준 장소 (볼거리·천문대·밤하늘 페이지가 같이 쓴다)
const SEOUL_PLACE = { name: "서울", lat: 37.5665, lon: 126.978 };
function getPlace() {
  try { const p = JSON.parse(store.get("place") || "null"); if (p && p.lat) return p; } catch { /* 기본값 */ }
  return SEOUL_PLACE;
}
function setPlace(p) { store.set("place", JSON.stringify({ name: p.name, lat: Number(p.lat), lon: Number(p.lon) })); }
// 기준 장소 표시 + 바꾸기(검색 · 내 위치). onChange(place)
function placePicker(el, onChange) {
  const draw = () => {
    const p = getPlace();
    el.innerHTML = `${icon("pin")}<span><span class="dim">기준</span> <b>${esc(p.name)}</b></span>
      <button type="button" class="sm quiet" data-a="here">${icon("loc")} 내 위치</button><button type="button" class="sm quiet" data-a="find">바꾸기</button>`;
    el.querySelector('[data-a="here"]').onclick = async () => {
      try { const m = await myLocation(); const p2 = { ...m, name: m.name.replace(/^내 위치 \((.*)\)$/, "$1") }; setPlace(p2); draw(); onChange(p2); }
      catch (e) { toast(esc(e.message), "warn"); }
    };
    el.querySelector('[data-a="find"]').onclick = () => {
      let picked = null;
      modal({ title: "기준 장소 바꾸기", confirmText: "이 장소로",
        body: `<div class="search-row"><input id="pp-q" placeholder="예: 강릉, 수원역, 별마로천문대"><button type="button" class="sm" id="pp-go">검색</button></div><div class="place-results" id="pp-res" style="margin-top:8px"></div>`,
        onOpen: (root) => {
          const go = async () => {
            const q = root.querySelector("#pp-q").value.trim();
            if (!q) return;
            const $r = root.querySelector("#pp-res");
            try {
              const list = await api("GET", `/api/places?q=${encodeURIComponent(q)}`);
              $r.innerHTML = list.map((x, i) => `<button type="button" class="place" data-i="${i}"><b>${esc(x.name)}</b><span>${esc(x.address || "")}</span></button>`).join("") || `<div class="dim">결과가 없어요</div>`;
              $r.querySelectorAll(".place").forEach((b) => (b.onclick = () => { picked = list[b.dataset.i]; $r.querySelectorAll(".place").forEach((x) => x.classList.toggle("on", x === b)); }));
            } catch (e) { $r.innerHTML = `<div class="dim">${esc(e.message)}</div>`; }
          };
          root.querySelector("#pp-go").onclick = go;
          root.querySelector("#pp-q").addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); go(); } });
        },
        onConfirm: () => { if (!picked) { toast("검색 결과에서 장소를 골라 주세요", "warn"); return false; } setPlace(picked); draw(); onChange(getPlace()); },
      });
    };
  };
  draw();
}

// 스크롤해서 화면에 들어오는 섹션을 한 번만 살짝 떠오르게 (홈·볼거리처럼 스크롤형 페이지)
function setupReveal() {
  const targets = document.querySelectorAll("main.landing .section, main.page .events, main.page #gallery, footer.site");
  if (!targets.length || !("IntersectionObserver" in window)) return;
  const io = new IntersectionObserver((ents) => ents.forEach((e) => {
    if (e.isIntersecting) { e.target.classList.add("in"); io.unobserve(e.target); }
  }), { rootMargin: "0px 0px -8% 0px" });
  targets.forEach((t) => { t.classList.add("reveal"); io.observe(t); });
}

// ------------------------------------------------------------------ 상단 바
function renderHeader(active) {
  const header = document.createElement("header");
  header.className = "top";
  const item = (key, href, ic, label) =>
    `<a href="${href}" class="${active === key ? "active" : ""}"${active === key ? ' aria-current="page"' : ""}>${icon(ic)}<span class="lbl">${label}</span></a>`;
  header.innerHTML = `
    <a class="brand" href="index.html" aria-label="별마중 홈">
      <svg viewBox="0 0 40 40" aria-hidden="true">
        <defs><linearGradient id="bm-road" x1="0" y1="1" x2="1" y2="0"><stop offset="0" stop-color="#8ccfff" stop-opacity=".25"/><stop offset="1" stop-color="#ffe0a0"/></linearGradient></defs>
        <circle cx="20" cy="20" r="18.5" fill="#0d1636" stroke="rgba(246,201,107,.45)"/>
        <path d="M7 33 C 13 27, 15 22, 22 19 S 27 14, 27.5 12.5" fill="none" stroke="url(#bm-road)" stroke-width="2.2" stroke-linecap="round"/>
        <g fill="#dfe8ff"><circle cx="11" cy="12" r="0.9"/><circle cx="15.5" cy="8.5" r="0.7"/><circle cx="33" cy="22" r="0.8"/></g>
        <path d="M29 4.8l1.5 3.4 3.4 1.5-3.4 1.5L29 14.6l-1.5-3.4L24.1 9.7l3.4-1.5z" fill="#f6c96b"/>
      </svg>
      <span class="wm">별마중<small>STARWARD</small></span>
    </a>
    <nav aria-label="주요 화면">
      ${item("home", "index.html", "home", "홈")}
      ${item("chat", "chat.html", "chat", "플래너")}
      ${item("guide", "guide.html", "star", "볼거리")}
      ${item("obs", "observatories.html", "pin", "천문대")}
      ${item("sky", "sky.html", "moon", "밤하늘")}
      ${item("plans", "plans.html", "plan", "내 계획")}
      ${item("logs", "logs.html", "log", "실행 기록")}
    </nav>
    <div class="status" id="health"><span class="dot"></span><span class="txt">연결 확인 중</span></div>`;
  document.body.prepend(header);
  setupReveal();
  const banner = document.createElement("div");
  banner.className = "banner";
  banner.id = "banner";
  banner.hidden = true;
  header.after(banner);
  checkHealth();
}

async function checkHealth() {
  const el = document.getElementById("health");
  const banner = document.getElementById("banner");
  const txt = el.querySelector(".txt");
  try {
    const h = await api("GET", "/api/health");
    el.classList.add(h.ok ? "ok" : "bad");
    txt.textContent = `${h.model} · ${h.agent_mode === "planner_worker" ? "planner-worker" : "single-agent"}`;
    if (h.missing_keys.length) {
      banner.innerHTML = `API 키 설정이 필요해요: <b>${h.missing_keys.map(esc).join(", ")}</b> — 서버의 <code>.env</code> 파일에 값을 넣고 다시 실행해 주세요.`;
      banner.hidden = false;
    }
  } catch (e) {
    el.classList.add("bad");
    txt.textContent = "서버 연결 안 됨";
    banner.textContent = `${e.message} (API 주소: ${API_BASE})`;
    banner.hidden = false;
  }
}
