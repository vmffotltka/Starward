// 내 계획 화면 (F3015, F3016, F3023): 목록 ↔ 상세, 관측 계획 / 내 일정 탭
renderHeader("plans");

const $list = document.getElementById("list");
const $detail = document.getElementById("detail");
const $count = document.getElementById("count");
const $filter = document.getElementById("filter");
const $filterBox = document.getElementById("filter-box");
let tab = "plans";
let plans = [];
let events = [];
let provider = "local";
let selected = Number(new URLSearchParams(location.search).get("id")) || null;
let selectedEvent = null;

const EDIT_FIELDS = [
  ["title", "제목", "text", true], ["night_date", "밤 날짜", "date"],
  ["observe_start", "관측 시작", "datetime-local"], ["observe_end", "관측 종료", "datetime-local"],
  ["depart_at", "출발 (선택)", "datetime-local"], ["return_at", "귀가 (선택)", "datetime-local"],
  ["memo", "메모", "text", true],
];

function emptyDetail(text, ic = "star") {
  $detail.innerHTML = `<div class="empty" style="margin-top:12vh">${icon(ic)}<br>${text}</div>`;
}

function span(p) { return [p.depart_at || p.observe_start, p.return_at || p.observe_end]; }
function overlapsOf(p) {
  const [s, e] = span(p);
  return plans.filter((o) => o.id !== p.id && o.night_date === p.night_date && s < span(o)[1] && span(o)[0] < e);
}

// ------------------------------------------------------------ 관측 계획
async function loadPlans() {
  try {
    const q = $filter.value ? `?night_date=${$filter.value}` : "";
    plans = await api("GET", `/api/plans${q}`);
    $count.textContent = plans.length ? `${plans.length}` : "";
    if (tab === "plans") renderPlanList();
  } catch (e) {
    $list.innerHTML = `<div class="empty">${esc(e.message)}</div>`;
  }
}

function renderPlanList() {
  if (!plans.length) {
    $list.innerHTML = `<div class="empty">${icon("plan")}<br>저장한 계획이 없어요.<br><a href="chat.html">플래너</a>에서 추천 후보를 저장해 보세요.</div>`;
    emptyDetail("저장한 계획이 생기면 여기에서 자세히 볼 수 있어요.");
    return;
  }
  const groups = {};
  plans.forEach((p) => (groups[p.night_date] = groups[p.night_date] || []).push(p));
  $list.innerHTML = Object.entries(groups).map(([night, items]) => `
    <div class="list-group">${fmt.day(night)} 밤</div>
    <div class="list">${items.map((p) => {
      const ov = overlapsOf(p);
      return `<button class="row ${p.id === selected ? "on" : ""}" data-id="${p.id}">
        <div class="t">${esc(p.site_name)} ${p.status ? `<span class="badge ${esc(p.status)}" style="margin-left:auto">${STATUS[p.status] || esc(p.status)}</span>` : ""}</div>
        <div class="s"><span class="mono">${fmt.hm(p.observe_start)}–${fmt.hm(p.observe_end)}</span> · #${p.id}${ov.length ? ` · <span style="color:var(--warn)">시간 겹침</span>` : ""}</div>
      </button>`;
    }).join("")}</div>`).join("");
  $list.querySelectorAll(".row").forEach((b) => (b.onclick = () => selectPlan(Number(b.dataset.id))));
  if (!selected || !plans.some((p) => p.id === selected)) selected = plans[0].id;
  selectPlan(selected);
}

function selectPlan(id) {
  selected = id;
  $list.querySelectorAll(".row").forEach((b) => b.classList.toggle("on", Number(b.dataset.id) === id));
  const p = plans.find((x) => x.id === id);
  if (!p) return emptyDetail("계획을 찾을 수 없어요.");
  const b = p.basis || {};
  const ov = overlapsOf(p);
  const marks = [];
  if (b.leave_by) marks.push({ at: b.leave_by, label: "철수", cls: "" });
  if (p.depart_at) marks.push({ at: p.depart_at, label: "출발", cls: "depart" });
  $detail.innerHTML = `
    <div class="eyebrow">Plan #${p.id} · ${fmt.day(p.night_date)} 밤</div>
    <div class="detail-head" style="margin-top:6px">
      <h2>${p.site_url ? `<a href="${esc(p.site_url)}" target="_blank" rel="noopener" style="color:inherit;text-decoration:none">${esc(p.site_name)}</a>` : esc(p.site_name)}</h2>
      <div class="right">
        <button class="sm gold" id="btn-cal">${icon("cal")} 캘린더 등록</button>
        <button class="sm" id="btn-edit">수정</button>
        <button class="sm danger" id="btn-del">삭제</button>
      </div>
    </div>
    <div id="cal-result"></div>
    <div class="big-time">${fmt.hm(p.observe_start)}<span>→</span>${fmt.hm(p.observe_end)}</div>
    <div style="color:var(--text-2);font-size:14px">${p.goal ? esc(GOAL[p.goal] || p.goal) : "관측"} · ${p.status ? `<span class="badge ${esc(p.status)}">${STATUS[p.status] || esc(p.status)}</span>` : ""}</div>
    ${ov.length ? `<div class="verdict warn" style="margin-top:14px">같은 밤에 시간이 겹치는 계획이 있어요: ${ov.map((o) => `<a href="#" data-goto="${o.id}">#${o.id} ${esc(o.site_name)}</a>`).join(", ")}</div>` : ""}
    <div class="section-label">그날 밤</div>
    ${b.dark ? nightRibbon({ night: p.night_date, dark: b.dark, moon: b.moon_up || [], observe: [p.observe_start, p.observe_end], hours: b.weather_hours, marks })
      : `<div class="k" style="color:var(--muted);font-size:13px">저장 당시의 하늘 정보가 없어요.</div>`}
    ${targetList(b.targets, { max: 8, title: "이 밤의 볼거리", sub: "관측 시간 안에서 가장 높이 뜨는 시각 · 방향 · 고도 (천체 위치 계산)" })}
    <dl class="kv">
      ${p.site_address ? `<dt>관측지</dt><dd>${esc(p.site_address)}</dd>` : ""}
      ${p.depart_at ? `<dt>출발</dt><dd class="mono">${fmt.dt(p.depart_at)}</dd>` : ""}
      ${b.leave_by ? `<dt>철수 시한</dt><dd class="mono">${fmt.dt(b.leave_by)}</dd>` : ""}
      ${p.return_at ? `<dt>귀가</dt><dd class="mono">${fmt.dt(p.return_at)}</dd>` : ""}
      ${b.weather ? `<dt>하늘 (저장 당시)</dt><dd>${esc(b.weather)} <span style="color:var(--faint);font-size:12px">· 기상청 단기예보</span></dd>` : ""}
      ${p.memo ? `<dt>메모</dt><dd>${esc(p.memo)}</dd>` : ""}
      <dt>기록</dt><dd style="color:var(--muted)">생성 <span class="mono">${fmt.dt(p.created_at)}</span>${p.updated_at !== p.created_at ? ` · 수정 <span class="mono">${fmt.dt(p.updated_at)}</span>` : ""}</dd>
    </dl>
    <form id="edit" hidden>
      <div class="section-label">계획 수정</div>
      <div class="form-grid">${EDIT_FIELDS.map(([k, label, type, wide]) =>
        `<label class="field ${wide ? "wide" : ""}">${label}<input name="${k}" type="${type}" value="${esc(p[k] || "")}"></label>`).join("")}
        <div class="wide" style="display:flex;gap:8px"><button class="gold" type="submit">저장</button><button type="button" class="quiet" id="edit-cancel">취소</button></div>
      </div>
    </form>`;
  $detail.querySelectorAll("[data-goto]").forEach((a) => (a.onclick = (e) => { e.preventDefault(); selectPlan(Number(a.dataset.goto)); }));
  const form = document.getElementById("edit");
  document.getElementById("btn-edit").onclick = () => { form.hidden = !form.hidden; if (!form.hidden) form.scrollIntoView({ behavior: "smooth", block: "nearest" }); };
  document.getElementById("edit-cancel").onclick = () => { form.hidden = true; };
  form.onsubmit = (e) => { e.preventDefault(); savePlanEdit(p, form); };
  document.getElementById("btn-del").onclick = () => deletePlan(p);
  document.getElementById("btn-cal").onclick = (e) => registerCalendar(p, e.currentTarget);
}

async function savePlanEdit(p, form) {
  const body = {};
  for (const [k] of EDIT_FIELDS) {
    const v = form.elements[k].value.trim();
    if (v !== (p[k] || "")) body[k] = v === "" ? null : v.slice(0, k === "night_date" ? 10 : 16);
  }
  if (!Object.keys(body).length) { form.hidden = true; return; }
  try {
    const r = await api("PUT", `/api/plans/${p.id}`, body);
    toast(r.overlaps.length ? `#${p.id} 수정됨 — 같은 밤 시간이 겹치는 계획: ${r.overlaps.map((o) => `#${o.id}`).join(", ")}` : `#${p.id} 수정됨`,
      r.overlaps.length ? "warn" : "");
    await loadPlans();
  } catch (err) { toast(esc(err.message), "err"); }
}

async function deletePlan(p) {
  if (!confirm(`#${p.id} ${p.site_name} 계획을 삭제할까요?`)) return;
  try {
    await api("DELETE", `/api/plans/${p.id}`);
    toast(`#${p.id} 삭제됨`);
    selected = null;
    await loadPlans();
  } catch (e) { toast(esc(e.message), "err"); }
}

async function registerCalendar(p, btn) {
  const out = document.getElementById("cal-result");
  btn.disabled = true;
  out.innerHTML = `<div class="thinking" style="margin-top:12px"><div class="spinner"></div>캘린더에 등록하는 중</div>`;
  try {
    const r = await api("POST", `/api/plans/${p.id}/calendar`);
    const where = r.provider === "google" ? "Google 캘린더" : "로컬 일정";
    // 결과를 버튼 바로 아래에도 남긴다 (알림만으로는 놓치기 쉬움)
    out.innerHTML = `<div class="verdict" style="margin-top:12px;border-color:rgba(127,220,171,.45)">
      <span style="color:var(--ok);font-weight:700">등록됨</span>
      <span>${where} · <b>${esc(r.event.title)}</b> <span class="mono">${fmt.dt(r.event.start)}–${fmt.hm(r.event.end)}</span>
      ${r.note ? `<br><span style="color:var(--muted)">${esc(r.note)}</span>` : ""}
      ${r.event.link ? ` · <a href="${esc(r.event.link)}" target="_blank" rel="noopener">캘린더에서 보기</a>` : ""}</span></div>`;
    toast(`${where}에 등록됨 · ${esc(r.event.title)}`);
    loadEvents();
  } catch (e) {
    out.innerHTML = `<div class="verdict warn" style="margin-top:12px"><span style="color:var(--bad);font-weight:700">실패</span><span>${esc(e.message)}</span></div>`;
    toast(esc(e.message), "err");
  }
  btn.disabled = false;
}

// ------------------------------------------------------------ 내 일정
function today() {
  const d = new Date(); const p = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
}

async function loadEvents() {
  try {
    const r = await api("GET", `/api/schedule?start=${today()}&days=30`);
    events = r.events;
    provider = r.provider;
    if (tab === "sched") renderEventList();
  } catch (e) {
    if (tab === "sched") $list.innerHTML = `<div class="empty">${esc(e.message)}</div>`;
  }
}

function renderEventList() {
  const where = provider === "google" ? "Google 캘린더" : "로컬 일정";
  $list.innerHTML = `<div class="list-group">${where} · 앞으로 30일</div>` + (events.length
    ? `<div class="list">${events.map((e, i) => `<button class="row ${selectedEvent === i ? "on" : ""}" data-i="${i}">
        <div class="t">${esc(e.title)}</div>
        <div class="s"><span class="mono">${fmt.dt(e.start)}–${fmt.hm(e.end)}</span>${e.plan_id ? ` · 관측 계획 #${esc(e.plan_id)}` : ""}</div></button>`).join("")}</div>`
    : `<div class="empty">${icon("cal")}<br>앞으로 30일 동안 일정이 없어요.</div>`);
  $list.querySelectorAll(".row").forEach((b) => (b.onclick = () => { selectedEvent = Number(b.dataset.i); renderEventList(); }));
  renderEventDetail(where);
}

function renderEventDetail(where) {
  const e = selectedEvent != null ? events[selectedEvent] : null;
  $detail.innerHTML = `
    <div class="eyebrow">Schedule · ${where}</div>
    <div class="detail-head" style="margin-top:6px"><h2>${e ? esc(e.title) : "그 밤의 내 일정"}</h2>
      ${e ? `<div class="right">${e.link ? `<a class="btn sm" href="${esc(e.link)}" target="_blank" rel="noopener">캘린더에서 보기</a>` : ""}<button class="sm danger" id="ev-del">삭제</button></div>` : ""}</div>
    ${e ? `<div class="big-time">${fmt.hm(e.start)}<span>→</span>${fmt.hm(e.end)}</div><div style="color:var(--text-2)">${fmt.day(e.start.slice(0, 10))}${e.plan_id ? ` · 관측 계획 #${esc(e.plan_id)} 에서 등록` : ""}</div>`
      : `<p style="color:var(--text-2);max-width:560px">플래너는 관측할 밤에 여기 있는 일정 시간(앞뒤 이동 시간 포함)을 관측 가능 시간에서 빼고 판단해요. 이 플래너가 등록한 관측 계획 일정은 제외해요.</p>`}
    <div class="section-label">일정 추가</div>
    <form id="ev-form" class="form-grid">
      <label class="field wide">제목<input name="title" required maxlength="100" placeholder="예: 회식"></label>
      <label class="field">시작<input name="start" type="datetime-local" required></label>
      <label class="field">종료<input name="end" type="datetime-local" required></label>
      <div class="wide"><button class="gold" type="submit">추가</button></div>
    </form>`;
  const del = document.getElementById("ev-del");
  if (del) del.onclick = async () => {
    if (!confirm(`'${e.title}' 일정을 삭제할까요?`)) return;
    try { await api("DELETE", `/api/schedule/${encodeURIComponent(e.id)}`); toast("일정 삭제됨"); selectedEvent = null; loadEvents(); }
    catch (err) { toast(esc(err.message), "err"); }
  };
  document.getElementById("ev-form").onsubmit = async (ev) => {
    ev.preventDefault();
    const f = ev.target.elements;
    try {
      await api("POST", "/api/schedule", { title: f.title.value, start: f.start.value.slice(0, 16), end: f.end.value.slice(0, 16) });
      toast("일정 추가됨");
      loadEvents();
    } catch (err) { toast(esc(err.message), "err"); }
  };
}

// ------------------------------------------------------------ 탭
document.querySelectorAll(".tabs button").forEach((b) => (b.onclick = () => {
  tab = b.dataset.tab;
  document.querySelectorAll(".tabs button").forEach((x) => x.classList.toggle("on", x === b));
  $filterBox.hidden = tab !== "plans";
  if (tab === "plans") renderPlanList(); else renderEventList();
}));
$filter.onchange = loadPlans;
loadPlans();
loadEvents();
