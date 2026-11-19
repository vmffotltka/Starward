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
  const site = { name: p.site_name, lat: p.site_lat, lon: p.site_lon };
  const trip = { origin: b.origin, site, observe: [p.observe_start, p.observe_end], travel: b.travel || {},
    leave_by: b.leave_by, depart_at: p.depart_at, return_at: p.return_at, return_estimated: b.return_estimated };
  $detail.innerHTML = `
    <div class="eyebrow">Plan #${p.id} · ${fmt.day(p.night_date)} 밤</div>
    <div class="detail-head" style="margin-top:6px">
      <h2>${p.site_url ? `<a href="${esc(p.site_url)}" target="_blank" rel="noopener" style="color:inherit;text-decoration:none">${esc(p.site_name)}</a>` : esc(p.site_name)}</h2>
      <div class="right">
        <button class="sm" id="btn-sky">${icon("star")} 이 밤 하늘 보기</button>
        <button class="sm gold" id="btn-cal">${icon("cal")} 캘린더 등록</button>
        <button class="sm" id="btn-edit">${icon("pin")} 수정</button>
        <button class="sm danger" id="btn-del">삭제</button>
      </div>
    </div>
    <div id="cal-result"></div>
    <div class="plan-sum">
      <div class="big-time">${fmt.hm(p.observe_start)}<span>→</span>${fmt.hm(p.observe_end)}</div>
      <div class="plan-sub">${p.goal ? esc(GOAL[p.goal] || p.goal) : "관측"} ${p.status ? `<span class="badge ${esc(p.status)}">${STATUS[p.status] || esc(p.status)}</span>` : ""}
        ${b.site_changed ? `<span class="badge plain">관측지 수정됨 · 하늘·볼거리는 이전 장소 기준</span>` : ""}</div>
    </div>
    ${ov.length ? `<div class="verdict warn" style="margin-top:14px">같은 밤에 시간이 겹치는 계획이 있어요: ${ov.map((o) => `<a href="#" data-goto="${o.id}">#${o.id} ${esc(o.site_name)}</a>`).join(", ")}</div>` : ""}
    <div class="section-label sl-row">일정 <button class="sm" id="btn-trip">${icon("car")} 일정 짜기 <span class="dim">출발지 · 들를 곳 · 귀가지</span></button></div>
    ${b.trip ? itineraryHtml(tripStepsFromTrip(b.trip))
      : itinerary(trip) || `<div class="k" style="color:var(--muted);font-size:13px">출발·귀가 정보가 없는 계획이에요. '일정 짜기'로 출발지와 귀가지를 정할 수 있어요.</div>`}
    ${p.site_lat ? `<div class="trip-map" id="plan-map"></div>` : ""}
    <div class="section-label">그날 밤</div>
    ${b.dark ? nightRibbon({ night: p.night_date, dark: b.dark, moon: b.moon_up || [], observe: [p.observe_start, p.observe_end], hours: b.weather_hours, marks })
      : `<div class="k" style="color:var(--muted);font-size:13px">저장 당시의 하늘 정보가 없어요.</div>`}
    ${targetList(b.targets, { max: 8, title: "이 밤의 볼거리", sub: "관측 시간 안에서 가장 높이 뜨는 시각 · 방향 · 고도 (천체 위치 계산)" })}
    <dl class="kv">
      ${p.site_address ? `<dt>관측지</dt><dd>${esc(p.site_address)}</dd>` : ""}
      ${b.weather ? `<dt>하늘 (저장 당시)</dt><dd>${esc(b.weather)} <span style="color:var(--faint);font-size:12px">· 기상청 단기예보</span></dd>` : ""}
      ${p.memo ? `<dt>메모</dt><dd>${esc(p.memo)}</dd>` : ""}
      <dt>기록</dt><dd style="color:var(--muted)">생성 <span class="mono">${fmt.dt(p.created_at)}</span>${p.updated_at !== p.created_at ? ` · 수정 <span class="mono">${fmt.dt(p.updated_at)}</span>` : ""}</dd>
    </dl>`;
  $detail.querySelectorAll("[data-goto]").forEach((a) => (a.onclick = (e) => { e.preventDefault(); selectPlan(Number(a.dataset.goto)); }));
  if (p.site_lat) tripMap(document.getElementById("plan-map"), { origin: b.origin, site, trip: b.trip });
  document.getElementById("btn-trip").onclick = () => openTripEditor({
    site: { ...site, address: p.site_address }, observe: [p.observe_start, p.observe_end], leave_by: b.leave_by, origin: b.origin, trip: b.trip,
    title: `#${p.id} ${p.site_name} 일정 짜기`, saveLabel: "일정 저장",
    onSave: async (t) => {
      try {
        await api("PUT", `/api/plans/${p.id}`, { depart_at: t.depart_at, return_at: t.return_at, basis: { ...b, trip: t } });
        toast(`#${p.id} 일정을 저장했어요`);
        await loadPlans();
        return true;
      } catch (e) { toast(esc(e.message), "err"); return false; }
    },
  });
  document.getElementById("btn-edit").onclick = () => editPlan(p);
  document.getElementById("btn-sky").onclick = () => {
    if (!p.site_lat) return toast("관측지 좌표가 없는 계획이에요", "warn");
    const top = (b.targets || []).find((x) => x.kind === "planet" || x.kind === "deep_sky") || (b.targets || [])[0];
    openSkySim({ lat: p.site_lat, lon: p.site_lon, name: p.site_name, date: p.night_date, at: p.observe_start,
      focus: top ? { key: top.key || skyKey(top), name: shortName(top.name), ra: top.ra, dec: top.dec } : null, bortle: 4, bortleNote: "추정" });
  };
  document.getElementById("btn-del").onclick = () => deletePlan(p);
  document.getElementById("btn-cal").onclick = (e) => registerCalendar(p, e.currentTarget);
}

// 계획 수정: 시간·메모 + 관측지(장소 검색 또는 지도에서 고르기)
async function editPlan(p) {
  let place = { name: p.site_name, address: p.site_address, lat: p.site_lat, lon: p.site_lon, url: p.site_url };
  let picker = null;
  const body = `<div class="edit-grid">
      <form class="form-grid" id="edit-form" onsubmit="return false">
        ${EDIT_FIELDS.map(([k, label, type, wide]) =>
          `<label class="field ${wide ? "wide" : ""}">${label}<input name="${k}" type="${type}" value="${esc(p[k] || "")}"></label>`).join("")}
      </form>
      <div class="edit-place">
        <label class="field">관측지<div class="search-row"><input id="place-q" placeholder="장소 이름으로 검색 (예: 안성맞춤천문과학관)"><button type="button" class="sm" id="place-go">검색</button></div></label>
        <div class="place-now" id="place-now"></div>
        <div class="place-results" id="place-results"></div>
        <div class="trip-map small" id="picker"></div>
      </div></div>`;
  const showNow = () => {
    document.getElementById("place-now").innerHTML = `${icon("pin")}<b>${esc(place.name)}</b><span>${esc(place.address || `${Number(place.lat).toFixed(4)}, ${Number(place.lon).toFixed(4)}`)}</span>`;
  };
  await modal({
    title: `계획 #${p.id} 수정`, body, confirmText: "저장", wide: true,
    onOpen: async (root) => {
      showNow();
      const $q = root.querySelector("#place-q"), $res = root.querySelector("#place-results");
      const search = async () => {
        if (!$q.value.trim()) return;
        $res.innerHTML = `<div class="dim">검색 중</div>`;
        try {
          const list = await api("GET", `/api/places?q=${encodeURIComponent($q.value.trim())}`);
          $res.innerHTML = list.length ? list.map((x, i) => `<button type="button" class="place" data-i="${i}"><b>${esc(x.name)}</b><span>${esc(x.address || "")}</span></button>`).join("")
            : `<div class="dim">검색 결과가 없어요</div>`;
          $res.querySelectorAll(".place").forEach((b) => (b.onclick = () => {
            place = list[b.dataset.i];
            $res.querySelectorAll(".place").forEach((x) => x.classList.toggle("on", x === b));
            showNow();
            picker?.move(place);
          }));
        } catch (e) { $res.innerHTML = `<div class="dim">${esc(e.message)}</div>`; }
      };
      root.querySelector("#place-go").onclick = search;
      $q.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); search(); } });
      if (p.site_lat) {
        picker = await pickerMap(root.querySelector("#picker"), place, async ({ lat, lon }) => {
          place = { name: "지도에서 고른 위치", address: null, lat, lon, url: null };
          showNow();
          try { const r = await api("GET", `/api/geo/region?lat=${lat.toFixed(5)}&lon=${lon.toFixed(5)}`); place = { ...place, name: `${r.name} (지도에서 고름)`, address: r.full }; showNow(); } catch { /* 이름 없이 좌표로 */ }
        });
      }
    },
    onConfirm: async (root) => {
      const f = root.querySelector("#edit-form").elements;
      const upd = {};
      for (const [k] of EDIT_FIELDS) {
        const v = f[k].value.trim();
        if (v !== (p[k] || "")) upd[k] = v === "" ? null : v.slice(0, k === "night_date" ? 10 : 16);
      }
      if (place.lat !== p.site_lat || place.lon !== p.site_lon) {
        Object.assign(upd, { site_name: place.name, site_address: place.address, site_lat: place.lat, site_lon: place.lon, site_url: place.url,
          basis: { ...(p.basis || {}), site_changed: true } });
      }
      if (!Object.keys(upd).length) return true;
      try {
        const r = await api("PUT", `/api/plans/${p.id}`, upd);
        toast(r.overlaps.length ? `#${p.id} 수정됨 — 같은 밤 시간이 겹치는 계획: ${r.overlaps.map((o) => `#${o.id}`).join(", ")}` : `#${p.id} 수정됨`,
          r.overlaps.length ? "warn" : "");
        await loadPlans();
        return true;
      } catch (err) { toast(esc(err.message), "err"); return false; }
    },
  });
}

async function deletePlan(p) {
  if (!(await confirmDialog("계획 삭제", `<b>#${p.id} ${esc(p.site_name)}</b> (${fmt.day(p.night_date)} 밤) 계획을 삭제할까요?<br>캘린더에 등록한 일정은 그대로 남아요.`))) return;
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
    if (!(await confirmDialog("일정 삭제", `<b>${esc(e.title)}</b> (${fmt.dt(e.start)}) 일정을 삭제할까요?`))) return;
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
