// 계획 관리 화면 (F3015, F3016, F3018)
renderHeader("plans");

const $list = document.getElementById("list");
const $count = document.getElementById("count");
const $filter = document.getElementById("filter");
const GOAL = { milky_way: "은하수", meteor: "유성우", stars: "별 관측", moon_ok: "달빛 무관 관측" };
const EDIT_FIELDS = [
  ["title", "제목", "text", true],
  ["night_date", "밤 날짜", "date"],
  ["observe_start", "관측 시작", "datetime-local"],
  ["observe_end", "관측 종료", "datetime-local"],
  ["depart_at", "출발 (선택)", "datetime-local"],
  ["return_at", "귀가 (선택)", "datetime-local"],
  ["memo", "메모", "text", true],
];

async function load() {
  try {
    const q = $filter.value ? `?night_date=${$filter.value}` : "";
    const plans = await api("GET", `/api/plans${q}`);
    render(plans);
  } catch (e) {
    $list.innerHTML = `<div class="empty">⚠ ${esc(e.message)}</div>`;
  }
}

function render(plans) {
  $count.textContent = `${plans.length}개`;
  if (!plans.length) {
    $list.innerHTML = `<div class="empty"><span class="big">🔭</span>저장한 계획이 없어요.<br><a href="index.html">대화</a>에서 추천 후보를 저장해 보세요.</div>`;
    return;
  }
  const groups = {};
  plans.forEach((p) => (groups[p.night_date] = groups[p.night_date] || []).push(p));
  $list.innerHTML = "";
  for (const [night, items] of Object.entries(groups)) {
    const g = document.createElement("div");
    g.className = "night-group";
    g.innerHTML = `<h2>✦ ${esc(night)} 밤 <span style="color:var(--muted);font-weight:500">· ${items.length}개</span></h2>`;
    items.forEach((p) => g.appendChild(card(p, items)));
    $list.appendChild(g);
  }
}

function overlapsWith(p, items) {
  const span = (x) => [x.depart_at || x.observe_start, x.return_at || x.observe_end];
  const [s, e] = span(p);
  return items.filter((o) => o.id !== p.id && s < span(o)[1] && span(o)[0] < e);
}

function card(p, sameNight) {
  const div = document.createElement("div");
  div.className = "plan-card";
  const ov = overlapsWith(p, sameNight);
  const b = p.basis || {};
  div.innerHTML = `
    <h3><span class="id">#${p.id}</span> ${esc(p.title)} ${p.status ? `<span class="badge ${esc(p.status)}">${STATUS[p.status] || esc(p.status)}</span>` : ""}
      ${ov.length ? `<span class="badge partial">⚠ 시간 겹침 ${ov.map((o) => "#" + o.id).join(", ")}</span>` : ""}</h3>
    <div class="when" style="display:flex;align-items:baseline;gap:10px;margin:-2px 0 12px">
      <span style="font-size:22px;font-weight:800;letter-spacing:-.02em;font-variant-numeric:tabular-nums">${fmt.hm(p.observe_start)}<span style="color:var(--muted);font-weight:500;margin:0 6px">→</span>${fmt.hm(p.observe_end)}</span>
      <span style="color:var(--text-2);font-weight:600">관측</span>
    </div>
    <dl class="kv">
      <dt>관측지</dt><dd>${p.site_url ? `<a href="${esc(p.site_url)}" target="_blank" rel="noopener">${esc(p.site_name)}</a>` : esc(p.site_name)}
        ${p.site_address ? `<span style="color:var(--muted)"> · ${esc(p.site_address)}</span>` : ""}</dd>
      <dt>관측</dt><dd><b>${fmt.dt(p.observe_start)} ~ ${fmt.hm(p.observe_end)}</b></dd>
      ${p.depart_at ? `<dt>출발</dt><dd>${fmt.dt(p.depart_at)}</dd>` : ""}
      ${p.return_at ? `<dt>귀가</dt><dd>${fmt.dt(p.return_at)}</dd>` : ""}
      ${p.goal ? `<dt>목표</dt><dd>${esc(GOAL[p.goal] || p.goal)}</dd>` : ""}
      ${b.weather ? `<dt>하늘(저장 당시)</dt><dd>${esc(b.weather)}</dd>` : ""}
      ${p.memo ? `<dt>메모</dt><dd>${esc(p.memo)}</dd>` : ""}
      <dt>생성</dt><dd>${fmt.dt(p.created_at)}${p.updated_at !== p.created_at ? ` · 수정 ${fmt.dt(p.updated_at)}` : ""}</dd>
    </dl>
    <div class="actions"><button class="edit small">✏️ 수정</button><button class="cal small">📅 캘린더 등록</button><button class="danger del small">삭제</button></div>
    <form class="form-grid" hidden></form>`;
  div.querySelector(".del").onclick = async () => {
    if (!confirm(`#${p.id} 계획을 삭제할까요?`)) return;
    try {
      await api("DELETE", `/api/plans/${p.id}`);
      toast(`#${p.id} 삭제됨`);
      load();
    } catch (e) { toast(esc(e.message), "err"); }
  };
  div.querySelector(".cal").onclick = async (e) => {
    e.target.disabled = true;
    try {
      const r = await api("POST", `/api/plans/${p.id}/calendar`);
      toast(`캘린더(${esc(r.provider)})에 등록됨: ${esc(r.event.title)} ${fmt.dt(r.event.start)}${r.note ? `<br>${esc(r.note)}` : ""}`);
      loadSchedule();
    } catch (err) { toast(esc(err.message), "err"); }
    e.target.disabled = false;
  };
  const form = div.querySelector("form");
  div.querySelector(".edit").onclick = () => {
    form.hidden = !form.hidden;
    if (!form.hidden && !form.childElementCount) buildForm(form, p);
  };
  return div;
}

function buildForm(form, p) {
  form.innerHTML = EDIT_FIELDS.map(([k, label, type, wide]) =>
    `<label class="${wide ? "wide" : ""}">${label}<input name="${k}" type="${type}" value="${esc(p[k] || "")}"></label>`).join("")
    + `<div class="wide" style="grid-column:1/-1;display:flex;gap:6px;"><button class="primary" type="submit">저장</button><button type="button" class="cancel">취소</button></div>`;
  form.querySelector(".cancel").onclick = () => { form.hidden = true; };
  form.onsubmit = async (e) => {
    e.preventDefault();
    const body = {};
    for (const [k] of EDIT_FIELDS) {
      const v = form.elements[k].value.trim();
      const old = p[k] || "";
      if (v !== old) body[k] = v === "" ? null : v.slice(0, k === "night_date" ? 10 : 16);
    }
    if (!Object.keys(body).length) { form.hidden = true; return; }
    try {
      const r = await api("PUT", `/api/plans/${p.id}`, body);
      if (r.overlaps.length) {
        toast(`#${p.id} 수정됨<br>⚠ 같은 날 시간이 겹치는 계획: ${r.overlaps.map((o) => `#${o.id} ${esc(o.title)}`).join(", ")}`, "warn");
      } else toast(`#${p.id} 수정됨`);
      load();
    } catch (err) { toast(esc(err.message), "err"); }
  };
}

// ---------------------------------------------------------------- 내 일정 (F3023)
const $sched = document.getElementById("sched-list");

function today() {
  const d = new Date();
  const p = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
}

async function loadSchedule() {
  try {
    const r = await api("GET", `/api/schedule?start=${today()}&days=30`);
    document.getElementById("sched-provider").textContent =
      `${r.provider === "google" ? "Google Calendar" : "로컬 저장소"} · 관측 계획을 세울 때 이 일정 시간은 피해서 판단해요`;
    if (!r.events.length) { $sched.innerHTML = `<div class="empty">앞으로 30일 동안 일정이 없어요.</div>`; return; }
    $sched.innerHTML = r.events.map((e) => `
      <div class="list-item" style="cursor:default;display:flex;align-items:center;gap:8px">
        <div style="flex:1"><div class="t">${esc(e.title)}</div>
          <div class="s">${fmt.dt(e.start)} ~ ${fmt.dt(e.end)}${e.plan_id ? ` · 관측 계획 #${esc(e.plan_id)}` : ""}</div></div>
        <button class="danger" data-id="${esc(e.id)}">삭제</button></div>`).join("");
    $sched.querySelectorAll("button[data-id]").forEach((b) => (b.onclick = async () => {
      try { await api("DELETE", `/api/schedule/${b.dataset.id}`); loadSchedule(); } catch (err) { toast(esc(err.message), "err"); }
    }));
  } catch (e) {
    $sched.innerHTML = `<div class="empty">⚠ ${esc(e.message)}</div>`;
  }
}

document.getElementById("sched-form").onsubmit = async (e) => {
  e.preventDefault();
  const f = e.target.elements;
  try {
    await api("POST", "/api/schedule", { title: f.title.value, start: f.start.value.slice(0, 16), end: f.end.value.slice(0, 16) });
    e.target.reset();
    toast("일정 추가됨");
    loadSchedule();
  } catch (err) { toast(esc(err.message), "err"); }
};
loadSchedule();

document.getElementById("reload").onclick = load;
document.getElementById("clear-filter").onclick = () => { $filter.value = ""; load(); };
$filter.onchange = load;
load();
