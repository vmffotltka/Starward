// 플래너(대화) 화면 (F3018, F3019)
renderHeader("chat");

const $messages = document.getElementById("messages");
const $thread = document.getElementById("thread");
const $intro = document.getElementById("intro");
const $input = document.getElementById("input");
const $send = document.getElementById("send");
let $progress = null;       // 처리 중에만 대화에 붙는 Agent 의 '생각 중' 말풍선
let $progressText = null;
const $metrics = document.getElementById("metrics");
const $tlEmpty = document.getElementById("tl-empty");
const $sessionLabel = document.getElementById("session-label");
const timeline = new Timeline(document.getElementById("timeline"), document.getElementById("stepper"));

let sessionId = store.get("sessionId");
let busy = false;

const PROMPTS = [
  ["재계획", "오늘이나 내일 밤 서울에서 출발해서 별 보고 새벽 2시 전엔 집에 와야 해", "var(--amber)"],
  ["관측지 지정", "오늘 밤 별마로천문대에서 별 보고 싶어. 새벽 4시까지 있을 수 있어", "var(--gold)"],
  ["볼거리", "오늘 밤 서울에서 볼 수 있는 행성이랑 별자리 알려줘", "var(--violet)"],
  ["유성우", "12월 쌍둥이자리 유성우 보러 가고 싶어. 서울 출발이야", "var(--sky)"],
];
const RUN_STATUS = {
  answered: ["추천 완료", "ok"], partial: ["조건부 추천", "partial"], asked: ["추가 정보 필요", "unknown_weather"],
  limit_reached: ["재계획 상한 도달", "fail"], exhausted: ["조건 조정 필요", "fail"], saved: ["저장됨", "ok"],
  error: ["오류", "fail"],
};

function updateSessionLabel() {
  $sessionLabel.textContent = sessionId ? `#${sessionId}` : "새 대화";
}

// 메시지 추가. 카드 등을 덧붙일 수 있게 본문 요소를 돌려준다.
function addMsg(role, html) {
  $intro.hidden = true;
  const div = document.createElement("div");
  div.className = `msg ${role}`;
  div.innerHTML = (role === "bot" ? `<div class="who">${icon("star")}</div>` : "") + `<div class="body">${html}</div>`;
  $thread.appendChild(div);
  $messages.scrollTop = $messages.scrollHeight;
  return div.querySelector(".body");
}

function conditionChips(cond) {
  const label = { origin: "출발지", nights: "밤", site_name: "관측지", region: "지역", goal: "목표", max_km: "최대 거리",
    depart_after: "출발", return_by: "귀가", stay_until: "체류 한계", min_observe_min: "최소 관측(분)" };
  const chips = [];
  for (const [group, fields] of Object.entries(cond || {})) {
    for (const [k, v] of Object.entries(fields)) {
      const val = k === "goal" ? GOAL[v] || v : Array.isArray(v) ? v.map(fmt.md).join(", ") : v;
      chips.push(`<span class="chip">${esc(group)} · ${esc(label[k] || k)} <b>${esc(val)}</b></span>`);
    }
  }
  return chips.length ? `<div class="chips">${chips.join("")}</div>` : "";
}

// 근거 항목 (src = 근거가 된 외부 데이터, F3011). 종류마다 아이콘 색이 다르다
function fact(ic, key, value, src, cls = ic) {
  return `<div class="fact ${cls}"><div class="k">${icon(ic)}${key}${src ? `<span class="src">${src}</span>` : ""}</div><div class="v">${value}</div></div>`;
}

function candidateCard(c, recommended) {
  const t = c.travel || {};
  const moon = c.moon_up && c.moon_up.length ? c.moon_up.map((m) => `${fmt.hm(m[0])}–${fmt.hm(m[1])}`).join(", ") : "없음";
  const facts = [
    fact("dusk", "어두운 시간", `<b>${fmt.hm(c.dark[0])}–${fmt.hm(c.dark[1])}</b>`, "천문연"),
    fact("moon", "달", moon, "천문연"),
    fact("cloud", "하늘", esc(c.weather?.summary || c.weather?.note || "확인 안 함"), "기상청"),
  ];
  if (t.depart_by) facts.push(fact("car", "출발", `이동 ${t.go_min}분 · 늦어도 <b>${fmt.hm(t.depart_by)}</b>`, "카카오모빌리티"));
  else if (t.go_min) facts.push(fact("car", "가는 길", `${t.go_min}분 · <b>${fmt.hm(t.arrive_at)}</b> 도착`, "카카오모빌리티"));
  if (t.back_min) facts.push(fact("back", "귀가", `이동 ${t.back_min}분 · 늦어도 <b>${fmt.hm(c.leave_by)}</b> 철수`, "카카오모빌리티"));
  else if (c.leave_by) facts.push(fact("clock", "철수 시한", `<b>${fmt.hm(c.leave_by)}</b>`));
  if (c.site.distance_km) facts.push(fact("pin", "거리", `직선 ${c.site.distance_km}km`, "카카오"));
  if (c.busy && c.busy.length) facts.push(fact("cal", "그 밤 일정", c.busy.map((b) => `${esc(b.title)} ${fmt.hm(b.start)}–${fmt.hm(b.end)}`).join(", "), "캘린더"));

  const marks = [];
  if (c.leave_by) marks.push({ at: c.leave_by, label: "철수", cls: "" });
  if (t.depart_by) marks.push({ at: t.depart_by, label: "출발", cls: "depart" });
  const time = c.observe
    ? `<span class="t">${fmt.hm(c.observe[0])}<span>→</span>${fmt.hm(c.observe[1])}</span><span class="sub">${fmt.md(c.night)} 밤 · ${esc(c.goal_label)} · <b class="mono">${c.observe_minutes}분</b></span>`
    : `<span class="t" style="color:var(--muted)">관측 불가</span><span class="sub">${fmt.md(c.night)} 밤 · ${esc(c.goal_label)}</span>`;
  const why = [...(c.reasons || []), ...(c.notes || [])];
  const div = document.createElement("div");
  div.className = `cand ${c.status}${c.no ? ` r${c.no}` : ""}`;
  const head = `
    <div class="cand-head">
      ${c.no ? `<span class="rank">${c.no}</span>` : ""}
      ${c.site.url ? `<a class="name" href="${esc(c.site.url)}" target="_blank" rel="noopener">${esc(c.site.name)}</a>` : `<span class="name">${esc(c.site.name)}</span>`}
      <div class="right">
        ${c.round ? `<span class="badge replan">재계획 R${c.round}</span>` : ""}
        <span class="badge ${c.status}">${STATUS[c.status]}</span>
        ${recommended ? `<button class="sm gold save">저장</button>` : ""}
      </div>
    </div>
    <div class="cand-time">${time}</div>
    ${(c.requested || []).map((q) => `<div class="req ${q.in_window ? "ok" : "no"}">${skyThumb({ ...q, kind: "planet" }, "mini")}
      <b>${esc(q.name)}</b> ${q.in_window ? `관측 시간 안에 보여요 · <span class="mono">${fmt.hm(q.best_at)}</span> ${esc(q.dir)} ${q.alt}°`
        : q.not_up ? "이 밤에는 높이 뜨지 않아요"
        : `관측 시간에는 낮아요 · <span class="mono">${fmt.hm(q.best_at)}</span>쯤 ${esc(q.dir)} ${q.alt}°로 가장 높아요`}</div>`).join("")}`;
  const sky = `${nightRibbon({ night: c.night, dark: c.dark, moon: c.moon_up || [], observe: c.observe, hours: c.weather?.hours, marks, legend: !recommended ? false : true })}
    <div class="facts">${facts.join("")}</div>`;
  const whyHtml = why.map((r) => `<div class="why">${esc(r)}</div>`).join("");
  if (!recommended || !c.observe) {
    div.innerHTML = head + sky + whyHtml;
    return div;
  }
  // 추천 후보: 일정(출발→도착→관측→철수→귀가 + 지도) · 하늘(근거) · 볼거리 탭
  const trip = { origin: c.origin, site: c.site, observe: c.observe, travel: t, leave_by: c.leave_by };
  const nT = (c.targets || []).length;
  div.innerHTML = head + `
    <div class="ctabs" role="tablist">
      <button class="on" data-t="trip" role="tab">${icon("car")}일정</button>
      <button data-t="sky" role="tab">${icon("cloud")}하늘·근거</button>
      ${nT ? `<button data-t="tg" role="tab">${icon("scope")}볼거리 <span class="mono">${nT}</span></button>` : ""}
    </div>
    <div class="cpanel" data-p="trip">
      <div class="trip-tools"><span class="dim">${c.origin ? `${esc(c.origin.name)} 출발 · 귀가 기준` : "출발지 없이 관측지 기준"}</span>
        <button class="sm see-sky">${icon("star")} 이 밤 하늘 보기</button>
        <button class="sm edit-trip">${icon("car")} 일정 짜기 <span class="dim">출발지 · 들를 곳 · 귀가지</span></button></div>
      <div class="trip-view">${itinerary(trip)}</div><div class="trip-map"></div>
      ${c.site.address ? `<div class="addr">${icon("pin")}${esc(c.site.address)}</div>` : ""}</div>
    <div class="cpanel" data-p="sky" hidden>${sky}</div>
    ${nT ? `<div class="cpanel" data-p="tg" hidden>${targetList(c.targets, { max: 8, title: "그 시간 볼거리", sub: "관측 시간 안에서 가장 높이 뜨는 시각 · 방향 · 고도" })}</div>` : ""}
    ${whyHtml}`;
  div.querySelectorAll(".ctabs button").forEach((b) => (b.onclick = () => {
    div.querySelectorAll(".ctabs button").forEach((x) => x.classList.toggle("on", x === b));
    div.querySelectorAll(".cpanel").forEach((p) => (p.hidden = p.dataset.p !== b.dataset.t));
  }));
  // 지도는 카드가 화면(DOM)에 붙은 뒤 그린다 (네이버 지도는 크기가 있는 요소가 필요). 경로 조회는 30분 캐시
  const mapEl = div.querySelector(".trip-map");
  setTimeout(() => tripMap(mapEl, { origin: c.origin, site: c.site }), 0);
  div.querySelector(".save").onclick = (e) => savePlan(c, e.currentTarget);
  div.querySelector(".see-sky").onclick = () => {
    const req = (c.requested || [])[0];
    const top = (c.targets || []).find((x) => x.kind === "planet" || x.kind === "deep_sky") || (c.targets || [])[0];
    const f = req ? { key: req.key, name: req.name } : top ? { key: top.key, name: shortName(top.name), ra: top.ra, dec: top.dec } : null;
    openSkySim({ lat: c.site.lat, lon: c.site.lon, name: c.site.name, date: c.night, at: c.observe[0], focus: f,
      bortle: guessBortle(c.site.distance_km), bortleNote: c.site.distance_km != null ? `출발지에서 ${c.site.distance_km}km — 추정` : "추정" });
  };
  div.querySelector(".edit-trip").onclick = () => openTripEditor({
    site: c.site, observe: c.observe, leave_by: c.leave_by, origin: c.origin, trip: c.trip,
    title: `${c.site.name} · ${fmt.md(c.night)} 밤 일정 짜기`, saveLabel: "이 일정으로 계획 저장",
    onSave: async (t) => {
      c.trip = t;
      div.querySelector(".trip-view").innerHTML = itineraryHtml(tripStepsFromTrip(t));
      tripMap(mapEl, { trip: t, site: c.site });
      return savePlan(c, div.querySelector(".save"), t);
    },
  });
  return div;
}

// trip: 일정 짜기로 만든 시간표 (있으면 출발·귀가 시각을 그 값으로). 이미 저장한 카드면 같은 계획을 고친다
async function savePlan(c, btn, trip = null) {
  const t = c.travel || {};
  const body = {
    title: `${c.site.name} ${c.night} 관측`,
    site_name: c.site.name, site_address: c.site.address, site_lat: c.site.lat, site_lon: c.site.lon, site_url: c.site.url,
    night_date: c.night, observe_start: c.observe[0], observe_end: c.observe[1],
    depart_at: trip ? trip.depart_at : t.depart_by || (t.go_min ? fmt.add(c.observe[0], -t.go_min) : null),
    return_at: trip ? trip.return_at : (t.back_min || t.go_min) ? fmt.add(c.observe[1], t.back_min || t.go_min) : null,
    goal: c.goal, status: c.status,
    basis: { dark: c.dark, moon_up: c.moon_up, weather: c.weather?.summary, weather_hours: c.weather?.hours,
      targets: c.targets, origin: c.origin, travel: t, leave_by: c.leave_by, candidate_id: c.candidate_id,
      return_estimated: !t.back_min && !!t.go_min, ...(trip ? { trip } : {}) },
  };
  btn.disabled = true;
  try {
    if (c.savedId) {
      await api("PUT", `/api/plans/${c.savedId}`, { depart_at: body.depart_at, return_at: body.return_at, basis: body.basis });
      toast(`계획 #${c.savedId} 일정을 고쳤어요 · <a href="plans.html?id=${c.savedId}">내 계획에서 보기</a>`);
      return true;
    }
    const r = await api("POST", "/api/plans", body);
    c.savedId = r.plan.id;
    if (r.overlaps.length) {
      toast(`계획 #${r.plan.id} 저장됨 — 같은 밤 시간이 겹치는 계획: ${r.overlaps.map((o) => `#${o.id}`).join(", ")}`, "warn");
    } else {
      toast(`계획 #${r.plan.id} 저장됨 · <a href="plans.html?id=${r.plan.id}">내 계획에서 보기</a>`);
    }
    btn.textContent = "저장됨";
    return true;
  } catch (e) {
    toast(esc(e.message), "err");
    btn.disabled = !!c.savedId;
    return false;
  }
}

function toolFailureSummary(errors) {
  if (!errors || !errors.length) return "";
  const groups = {};
  for (const e of errors) {
    const key = `${TOOL_LABEL[e.tool] || e.tool || e.step} · ${e.code}`;
    groups[key] = (groups[key] || 0) + 1;
  }
  return `<div class="tool-fail">일부 조회 실패 — 나머지 단계는 계속 진행했어요: ${Object.entries(groups)
    .map(([k, n]) => `${esc(k)}${ERROR_HINT[k.split(" · ")[1]] ? ` (${esc(ERROR_HINT[k.split(" · ")[1]])})` : ""}${n > 1 ? ` ×${n}` : ""}`).join(", ")}</div>`;
}

// 후속 질문 말풍선: 마지막 답변 아래에만. 누르면 그대로 보낸다
function showSuggestions(body, list) {
  $thread.querySelectorAll(".suggest").forEach((el) => el.remove());
  if (!list || !list.length) return;
  const box = document.createElement("div");
  box.className = "suggest";
  box.innerHTML = `<div class="lbl">이어서 물어보기</div>` + list.map((q, i) =>
    `<button type="button" data-i="${i}">${icon("reply")}${esc(q)}</button>`).join("");
  box.querySelectorAll("button").forEach((b) => (b.onclick = () => send(list[b.dataset.i])));
  body.appendChild(box);
  $messages.scrollTop = $messages.scrollHeight;
}

// reuseMsg: 스트리밍으로 문장이 먼저 나온 메시지. 그 자리에 최종 결과를 채워 화면이 튀지 않게 한다
function renderResult(r, reuseMsg = null) {
  sessionId = r.session_id;
  store.set("sessionId", sessionId);
  updateSessionLabel();
  const st = r.intent !== "PLAN" && r.status === "answered" ? ["답변 완료", "ok"] : RUN_STATUS[r.status];
  const meta = [st ? `<span class="badge ${st[1]}">${st[0]}</span>` : "",
    r.replan_count ? `<span class="badge replan">재계획 ${r.replan_count}회</span>` : ""].join("");
  const html = `<div class="bubble">${md(r.reply)}${toolFailureSummary(r.errors)}${r.intent === "PLAN" ? conditionChips(r.conditions) : ""}</div>
    ${meta ? `<div class="meta fade-in">${meta}</div>` : ""}`;
  let body;
  if (reuseMsg) {
    body = reuseMsg.querySelector(".body");
    body.innerHTML = html;
  } else {
    body = addMsg("bot", html);
  }
  const rec = r.candidates.filter((c) => c.no).sort((a, b) => a.no - b.no);
  const others = r.candidates.filter((c) => !c.no);
  if (rec.length || others.length) {
    const box = document.createElement("div");
    box.className = "cands";
    rec.forEach((c, i) => { const el = candidateCard(c, true); el.style.animationDelay = `${i * 70}ms`; box.appendChild(el); });
    if (others.length) {
      const det = document.createElement("details");
      det.className = "more";
      det.innerHTML = `<summary>제외·기타 후보 ${others.length}개와 제외 사유</summary>`;
      const inner = document.createElement("div");
      inner.className = "cands";
      others.forEach((c) => inner.appendChild(candidateCard(c, false)));
      det.appendChild(inner);
      box.appendChild(det);
    }
    body.appendChild(box);
  }
  // 사실 조회에서 계산한 볼거리는 목록으로도 보여 준다
  for (const s of r.sky_targets || []) {
    const box = document.createElement("div");
    box.className = "cand";
    box.style.marginTop = "14px";
    box.innerHTML = `<div class="cand-head"><span class="name">${esc(s.place)}</span><span class="sub" style="color:var(--muted);font-size:13px">${fmt.md(s.date)} 밤 · 어두운 시간 ${fmt.hm(s.window[0])}–${fmt.hm(s.window[1])}</span></div>`
      + targetList(s.targets, { max: 8, sub: "가장 높이 뜨는 시각 · 방향 · 고도 (천체 위치 계산)" });
    body.appendChild(box);
  }
  showSuggestions(body, r.suggestions);
  if (r.intent === "PLAN" && typeof syncCond === "function") syncCond(r.conditions);
  const m = r.metrics;
  $metrics.innerHTML = [["소요", fmt.ms(m.elapsed_ms)], ["LLM", `${m.llm_calls}회`], ["Tool", `${m.tool_calls}회`],
    ["재계획", `${r.replan_count}회`]].map(([k, v]) => `<span>${k} <b>${v}</b></span>`).join("");
}

// 답변 문장 스트리밍: '생각 중' 말풍선이 그대로 답변 말풍선으로 자라난다 (화면 갱신은 프레임당 한 번)
let streamText = "", streamBubble = null, streamRaf = 0;
function streamDelta(text) {
  if (!$progress) return;
  if (!streamBubble) {
    const body = $progress.querySelector(".body");
    body.innerHTML = `<div class="bubble streaming"></div>`;
    streamBubble = body.firstElementChild;
    streamText = "";
  }
  streamText += text;
  if (!streamRaf) {
    streamRaf = requestAnimationFrame(() => {
      streamRaf = 0;
      if (!streamBubble) return;
      const nearBottom = $messages.scrollHeight - $messages.scrollTop - $messages.clientHeight < 120;
      streamBubble.innerHTML = md(streamText) + `<span class="caret"></span>`;
      if (nearBottom) $messages.scrollTop = $messages.scrollHeight;
    });
  }
}

async function sendStream(message) {
  const res = await fetch(API_BASE + "/api/chat/stream", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ session_id: sessionId, message }),
  });
  if (!res.ok || !res.body) throw new ApiError("스트리밍 연결 실패", res.status);
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buf = "", result = null;
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buf += decoder.decode(value, { stream: true });
    let idx;
    while ((idx = buf.indexOf("\n\n")) >= 0) {
      const block = buf.slice(0, idx);
      buf = buf.slice(idx + 2);
      const ev = (block.match(/^event: (.*)$/m) || [])[1];
      const data = (block.match(/^data: (.*)$/m) || [])[1];
      if (!ev || !data) continue;
      const obj = JSON.parse(data);
      if (ev === "trace") {
        timeline.add(obj);
        const node = timeline.current();
        let text = NODE_LABEL[node] || "준비 중";
        if (obj.type === "tool_call") text += ` · ${TOOL_LABEL[obj.payload.tool] || obj.payload.tool}`;
        if (obj.type === "replan") text = `재계획 ${obj.payload.replan_count} · ${obj.payload.strategy_label}`;
        if ($progressText) $progressText.textContent = text;
      } else if (ev === "delta" && obj.kind === "reply") {
        streamDelta(obj.text);
      } else if (ev === "result") {
        result = obj;
      } else if (ev === "error") {
        throw new ApiError(obj.message || "처리 중 오류", 500);
      }
    }
  }
  if (!result) throw new ApiError("응답을 받지 못했어요", 500);
  return result;
}

async function send(message) {
  if (busy) return;
  message = withCond(message || "");          // 조건 칩에서 새로 고른 값이 있으면 함께 보낸다 (문장 없이 칩만 골라도 됨)
  if (!message.trim()) return;
  closeCondPop();
  busy = true;
  $send.disabled = true;
  $thread.querySelectorAll(".suggest").forEach((el) => el.remove());
  addMsg("user", `<div class="bubble">${esc(message)}</div>`);
  $input.value = "";
  timeline.clear();
  $tlEmpty.hidden = true;
  $metrics.textContent = "처리 중";
  $progress = addMsg("bot", `<div class="thinking"><div class="spinner"></div><span>준비 중</span></div>`).closest(".msg");
  $progressText = $progress.querySelector(".thinking span");
  try {
    let r;
    try {
      r = await sendStream(message);
    } catch (e) {
      if (e.status === 0 || e instanceof TypeError) throw new ApiError("서버에 연결할 수 없어요. 백엔드가 실행 중인지 확인해 주세요.", 0);
      r = await api("POST", "/api/chat", { session_id: sessionId, message });   // 스트리밍이 안 되면 일반 요청으로
      timeline.render(r.trace);
    }
    const msg = $progress;
    $progress = null;                     // 이 메시지는 이제 답변이다 (아래 finally 에서 지우지 않게)
    streamBubble = null;
    renderResult(r, msg);
    const $title = document.getElementById("chat-title");
    if ($title.textContent === "관측 플래너") $title.textContent = message.slice(0, 40);
    loadConversations();
  } catch (e) {
    $progress?.remove();
    addMsg("bot", `<div class="bubble">${esc(e.message)}</div>`);
    $metrics.textContent = "오류";
  } finally {
    busy = false;
    $send.disabled = false;
    $progress?.remove();
    $progress = $progressText = null;
    streamBubble = null;
    $input.focus();
  }
}

document.getElementById("composer").addEventListener("submit", (e) => { e.preventDefault(); send($input.value); });
$input.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); send($input.value); }
});function resetView() {
  $thread.querySelectorAll(".msg, .suggest").forEach((m) => m.remove());
  timeline.clear();
  $tlEmpty.hidden = false;
  $metrics.textContent = "대기 중";
}
function startNew() {
  if (busy) return;
  Object.assign(COND, { date: null, depart: null, ret: null, origin: COND.origin?.lat ? COND.origin : null });   // 내 위치는 남긴다
  condDirty = false;
  drawCond();
  sessionId = null;
  store.del("sessionId");
  updateSessionLabel();
  resetView();
  $intro.hidden = false;
  document.getElementById("chat-title").textContent = "관측 플래너";
  markActive();
  $input.focus();
}
document.getElementById("new-session").onclick = startNew;

// ------------------------------------------------------------ 왼쪽 대화 목록
const $convList = document.getElementById("conv-list");
let conversations = [];

function ago(s) {
  const min = Math.round((Date.now() - new Date(s).getTime()) / 60000);
  if (min < 1) return "방금";
  if (min < 60) return `${min}분 전`;
  if (min < 60 * 24) return `${Math.round(min / 60)}시간 전`;
  return fmt.dt(s).slice(5, 10).replace("-", "/");
}
function markActive() {
  $convList.querySelectorAll(".conv").forEach((el) => el.classList.toggle("on", el.dataset.id === sessionId));
}
async function loadConversations() {
  try {
    conversations = await api("GET", "/api/conversations");
  } catch (e) {
    $convList.innerHTML = `<div class="empty">${esc(e.message)}</div>`;
    return;
  }
  document.getElementById("conv-count").textContent = conversations.length || "";
  if (!conversations.length) {
    $convList.innerHTML = `<div class="empty">아직 대화가 없어요.<br>질문을 보내면 여기에 쌓여요.</div>`;
    return;
  }
  $convList.innerHTML = conversations.map((c) => `
    <div class="conv" data-id="${esc(c.session_id)}" role="button" tabindex="0">
      <div class="ct">${esc(c.title || "(제목 없음)")}</div>
      <div class="cs">${c.turns > 1 ? `<span>요청 ${c.turns}</span> · ` : ""}<span>${ago(c.updated_at)}</span></div>
      <button class="cdel quiet sm" title="대화 삭제" aria-label="대화 삭제">✕</button>
    </div>`).join("");
  $convList.querySelectorAll(".conv").forEach((el) => {
    el.onclick = () => openConversation(el.dataset.id);
    el.onkeydown = (e) => { if (e.key === "Enter") openConversation(el.dataset.id); };
    el.querySelector(".cdel").onclick = (e) => { e.stopPropagation(); deleteConversation(el.dataset.id); };
  });
  markActive();
}

async function openConversation(id) {
  if (busy) return;
  let conv;
  try { conv = await api("GET", `/api/conversations/${encodeURIComponent(id)}`); } catch (e) { toast(esc(e.message), "err"); return; }
  sessionId = id;
  store.set("sessionId", id);
  updateSessionLabel();
  resetView();
  document.getElementById("chat-title").textContent = conv.title || "관측 플래너";
  markActive();
  for (const t of conv.turns) {
    addMsg("user", `<div class="bubble">${esc(t.user_message)}</div>`);
    renderResult({ ...t.result, session_id: id, suggestions: [] });
  }
  // 마지막 요청의 실행 과정은 실행 로그에서 다시 그린다 (로깅 Agent 가 저장한 그대로)
  try {
    const log = await api("GET", `/api/logs/${encodeURIComponent(id)}`);
    const last = log.runs[log.runs.length - 1];
    if (last) { $tlEmpty.hidden = true; timeline.render(last.events); }
  } catch { /* 실행 로그가 지워졌으면 과정만 비워 둔다 */ }
  $messages.scrollTop = $messages.scrollHeight;
}

document.getElementById("conv-clear").onclick = async () => {
  if (!conversations.length) return toast("지울 대화가 없어요", "warn");
  if (!(await confirmDialog("대화 전체 삭제", `대화 <b>${conversations.length}개</b>를 모두 목록에서 삭제할까요?<br>저장한 계획과 실행 기록은 그대로 남아요. 실행 기록은 실행 기록 화면에서 따로 지울 수 있어요.`, "모두 삭제"))) return;
  try {
    const r = await api("DELETE", "/api/conversations");
    toast(`대화 ${r.deleted}개 삭제됨`);
    startNew();
    loadConversations();
  } catch (e) { toast(esc(e.message), "err"); }
};

async function deleteConversation(id) {
  const c = conversations.find((x) => x.session_id === id);
  if (!(await confirmDialog("대화 삭제", `<b>${esc(c?.title || id)}</b> 대화를 목록에서 삭제할까요?<br>저장한 계획과 실행 기록은 그대로 남아요.`))) return;
  try {
    await api("DELETE", `/api/conversations/${encodeURIComponent(id)}`);
    toast("대화 삭제됨");
    if (id === sessionId) startNew();
    loadConversations();
  } catch (e) { toast(esc(e.message), "err"); }
}
document.getElementById("prompts").innerHTML = PROMPTS.map(([k, q, c], i) =>
  `<button type="button" class="prompt" data-i="${i}" style="--c:${c}"><span class="eyebrow">${esc(k)}</span>${esc(q)}</button>`).join("");
document.getElementById("pi-chat").innerHTML = icon("chat");
document.getElementById("pi-run").innerHTML = icon("log");

// ------------------------------------------------------------ 입력 조건 칩: 날짜 · 출발지 · 출발 시각 · 귀가
// 칩에서 고른 값은 다음 메시지 끝에 "(조건: …)" 으로 붙어 Agent 에 전달된다. Agent 가 이해한 조건이 돌아오면 칩도 그 값으로 맞춘다.
const COND = { date: null, origin: null, depart: null, ret: null };
let condDirty = false;
const $cond = document.getElementById("cond-bar");
const CHIPS = [["date", "cal", "날짜"], ["origin", "pin", "출발지"], ["depart", "car", "출발 시각"], ["ret", "home", "귀가"]];
const addDays = (n) => { const d = new Date(); d.setDate(d.getDate() + n); const p = (x) => String(x).padStart(2, "0"); return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`; };

function condValue(k) {
  const v = COND[k];
  if (!v) return null;
  if (k === "date") return v.label;
  if (k === "origin") return v.name;
  return k === "depart" ? `${v} 이후` : `${v} 전`;
}
function condSuffix() {
  const parts = [];
  if (COND.date) parts.push(COND.date.label);
  if (COND.origin) parts.push(`${COND.origin.name} 출발`);
  if (COND.depart) parts.push(`${COND.depart} 이후 출발`);
  if (COND.ret) parts.push(`${COND.ret} 전 귀가`);
  return parts.join(", ");
}
function withCond(message) {
  if (!condDirty || !condSuffix()) return message;
  condDirty = false;
  drawCond();
  return message.trim() ? `${message.trim()}\n(조건: ${condSuffix()})` : `${condSuffix()} 조건으로 별 보러 갈 계획 짜줘`;
}
function drawCond() {
  $cond.innerHTML = CHIPS.map(([k, ic, label]) => {
    const v = condValue(k);
    return `<button type="button" class="cchip ${v ? "set" : ""}${condDirty && v ? " dirty" : ""}" data-k="${k}">${icon(ic)}<span class="cl">${label}</span>${v ? `<b>${esc(v)}</b><i class="cx" data-x="${k}" title="지우기">✕</i>` : ""}</button>`;
  }).join("") + (condDirty ? `<span class="cnote">다음 메시지와 함께 전달돼요</span>` : "");
  $cond.querySelectorAll(".cchip").forEach((b) => (b.onclick = (e) => {
    if (e.target.dataset.x) { COND[e.target.dataset.x] = null; condDirty = true; drawCond(); return; }
    openCondPop(b.dataset.k, b);
  }));
}
function setCond(k, v) { COND[k] = v; condDirty = true; closeCondPop(); drawCond(); $input.focus(); }
function closeCondPop() { document.querySelectorAll(".cpop").forEach((p) => p.remove()); }
function openCondPop(k, chip) {
  const open = document.querySelector(`.cpop[data-k="${k}"]`);
  closeCondPop();
  if (open) return;
  const pop = document.createElement("div");
  pop.className = "cpop";
  pop.dataset.k = k;
  const opt = (label, val) => `<button type="button" class="sm" data-v='${esc(JSON.stringify(val))}'>${label}</button>`;
  if (k === "date") {
    const sat = (() => { const d = new Date(); const add = (6 - d.getDay() + 7) % 7; return addDays(add); })();
    pop.innerHTML = `<div class="cp-t">어느 밤에 볼까요?</div><div class="cp-opts">${opt("오늘 밤", { iso: addDays(0), label: "오늘 밤" })}${opt("내일 밤", { iso: addDays(1), label: "내일 밤" })}
      ${opt("이번 토요일", { iso: sat, label: `${fmt.md(sat)} 토요일 밤` })}${opt("이번 주말 중", { iso: null, label: "이번 주말 밤 중" })}</div>
      <div class="cp-row"><input type="date" id="cp-date" min="${addDays(0)}"><button type="button" class="sm gold" id="cp-ok">정하기</button></div>`;
  } else if (k === "origin") {
    pop.innerHTML = `<div class="cp-t">어디서 출발해요?</div><div class="cp-row"><input id="cp-place" placeholder="예: 서울, 강남역, 수원시" value="${esc(COND.origin?.name || "")}"><button type="button" class="sm gold" id="cp-ok">정하기</button></div>
      <div class="cp-opts"><button type="button" class="sm" id="cp-here">${icon("loc")} 내 위치</button>${opt("서울", { name: "서울" })}${opt("수원", { name: "수원" })}${opt("인천", { name: "인천" })}</div>`;
  } else {
    const times = k === "depart" ? ["17:00", "18:00", "19:00", "20:00", "21:00"] : ["23:00", "00:00", "01:00", "02:00", "03:00", "04:00"];
    pop.innerHTML = `<div class="cp-t">${k === "depart" ? "몇 시 이후에 출발할 수 있어요?" : "몇 시 전에 집에 와야 해요?"}</div>
      <div class="cp-opts">${times.map((t) => opt(t, t)).join("")}</div><div class="cp-row"><input type="time" id="cp-time"><button type="button" class="sm gold" id="cp-ok">정하기</button></div>`;
  }
  $cond.appendChild(pop);
  pop.style.left = `${chip.offsetLeft}px`;
  pop.querySelectorAll("[data-v]").forEach((b) => (b.onclick = () => setCond(k, JSON.parse(b.dataset.v))));
  const ok = pop.querySelector("#cp-ok");
  if (ok) ok.onclick = () => {
    if (k === "date") { const v = pop.querySelector("#cp-date").value; if (v) setCond(k, { iso: v, label: dayLabel(v) }); }
    else if (k === "origin") { const v = pop.querySelector("#cp-place").value.trim(); if (v) setCond(k, { name: v }); }
    else { const v = pop.querySelector("#cp-time").value; if (v) setCond(k, v); }
  };
  const here = pop.querySelector("#cp-here");
  if (here) here.onclick = async () => {
    here.disabled = true;
    try { const p = await myLocation(); setCond("origin", { name: p.name.replace(/^내 위치 \((.*)\)$/, "$1"), lat: p.lat, lon: p.lon }); loadGuide(); }
    catch (e) { toast(esc(e.message), "warn"); here.disabled = false; }
  };
  pop.querySelector("input")?.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); ok?.click(); } });
  setTimeout(() => document.addEventListener("mousedown", function off(ev) {
    if (!pop.contains(ev.target) && !ev.target.closest(".cchip")) { pop.remove(); document.removeEventListener("mousedown", off); }
  }), 0);
}
// Agent 가 이해한 조건으로 칩을 맞춘다 (사용자가 문장으로 바꾼 조건도 칩에 보이게)
function syncCond(conditions) {
  if (!conditions) return;
  const base = conditions["기준"] || {}, lim = conditions["제약"] || {};
  if (base.origin && COND.origin?.name !== base.origin) COND.origin = { name: base.origin };
  if (base.nights && base.nights.length) COND.date = { iso: base.nights[0], label: base.nights.length > 1 ? `${fmt.md(base.nights[0])} 외 ${base.nights.length - 1}밤` : dayLabel(base.nights[0]) };
  if (lim.depart_after) COND.depart = lim.depart_after;
  if (lim.return_by) COND.ret = lim.return_by;
  condDirty = false;
  drawCond();
}
drawCond();

// ------------------------------------------------------------ 왼쪽 탭: 볼거리 가이드 / 대화
const $guide = document.getElementById("guide-list");
let guideData = null;
function setSide(tab) {
  document.querySelectorAll("[data-side]").forEach((b) => b.classList.toggle("on", b.dataset.side === tab));
  $guide.hidden = tab !== "guide";
  document.getElementById("guide-sub").hidden = tab !== "guide";
  $convList.hidden = tab !== "conv";
  document.getElementById("conv-foot").hidden = tab !== "conv";
  store.set("sideTab", tab);
}
document.querySelectorAll("[data-side]").forEach((b) => (b.onclick = () => setSide(b.dataset.side)));

async function loadGuide() {
  const o = COND.origin?.lat ? COND.origin : { name: "서울", lat: 37.5665, lon: 126.978 };
  const $sub = document.getElementById("guide-sub");
  $sub.innerHTML = `<span>${esc(o.name)} 기준 · 10일</span><button type="button" class="quiet sm" id="guide-here">${icon("loc")} 내 위치</button><a href="guide.html">전체 →</a>`;
  document.getElementById("guide-here").onclick = async () => {
    try { const p = await myLocation(); COND.origin = { name: p.name.replace(/^내 위치 \((.*)\)$/, "$1"), lat: p.lat, lon: p.lon }; condDirty = true; drawCond(); loadGuide(); }
    catch (e) { toast(esc(e.message), "warn"); }
  };
  try {
    guideData = await api("GET", `/api/sky/upcoming?lat=${o.lat}&lon=${o.lon}&name=${encodeURIComponent(o.name)}`);
    guideList($guide, guideData, { onOpen: (obj) => openSkyDetail(obj, { nights: guideData.nights, place: guideData.place, onPlan: planFromGuide,
      lat: guideData.lat, lon: guideData.lon }) });
  } catch (e) { $guide.innerHTML = `<div class="empty">${esc(e.message)}</div>`; }
}
// 가이드에서 "이 밤 계획" → 날짜 칩을 그 밤으로, 출발지가 있으면 바로 보내고 없으면 출발지를 먼저 묻는다
function planFromGuide(date, o) {
  if (busy) return toast("지금 요청을 처리하는 중이에요", "warn");
  COND.date = { iso: date, label: dayLabel(date) };
  condDirty = true;
  drawCond();
  const msg = planPrompt(o);
  if (COND.origin) { send(msg); return; }
  $input.value = msg;
  openCondPop("origin", $cond.querySelector('[data-k="origin"]'));
  toast("출발지를 정하고 보내기를 누르면 그 밤 계획을 짜요");
}
document.querySelectorAll(".prompt").forEach((b) => (b.onclick = () => send(PROMPTS[b.dataset.i][1])));
updateSessionLabel();
setSide(store.get("sideTab") || "guide");
loadGuide();

// 메인 화면에서 넘어온 질문은 바로 실행
const q = new URLSearchParams(location.search).get("q");
loadConversations().then(() => {
  if (q) {
    history.replaceState(null, "", "chat.html");
    sessionId = null;            // 메인에서 고른 질문은 새 대화로
    store.del("sessionId");
    updateSessionLabel();
    send(q);
  } else if (sessionId && conversations.some((c) => c.session_id === sessionId)) {
    openConversation(sessionId);  // 마지막으로 보던 대화를 다시 연다
  }
});
