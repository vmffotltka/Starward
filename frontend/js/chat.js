// 대화 화면 (F3018, F3019)
renderHeader("chat");

const $messages = document.getElementById("messages");
const $input = document.getElementById("input");
const $send = document.getElementById("send");
const $progress = document.getElementById("progress");
const $progressText = document.getElementById("progress-text");
const $metrics = document.getElementById("metrics");
const $sessionLabel = document.getElementById("session-label");
const timeline = new Timeline(document.getElementById("timeline"));

let sessionId = store.get("sessionId");
let busy = false;

const EXAMPLES = [
  "이번 주 금요일이나 토요일 밤에 별 보러 가고 싶어. 서울 출발, 새벽 2시 전 귀가",
  "오늘 밤 별마로천문대에서 별 보고 싶어. 새벽 4시까지 있을 수 있어",
  "12월 쌍둥이자리 유성우 보러 가고 싶어. 서울 출발이야",
  "오늘 서울 월몰 몇 시야?",
  "1번 저장해줘",
];
const RUN_STATUS = {
  answered: ["추천 완료", "ok"], partial: ["조건부 추천", "partial"], asked: ["추가 정보 필요", "unknown_weather"],
  limit_reached: ["재계획 상한 도달", "fail"], exhausted: ["조건 조정 필요", "fail"], saved: ["저장됨", "ok"],
  error: ["오류", "fail"],
};

function updateSessionLabel() {
  $sessionLabel.textContent = sessionId ? `세션 ${sessionId}` : "새 세션";
}

function addMsg(role, html) {
  const div = document.createElement("div");
  div.className = `msg ${role}`;
  div.innerHTML = html;
  $messages.appendChild(div);
  $messages.scrollTop = $messages.scrollHeight;
  return div;
}

function conditionChips(cond) {
  const label = { origin: "출발지", nights: "밤", site_name: "관측지", region: "지역", goal: "목표", max_km: "최대 거리",
    depart_after: "출발", return_by: "귀가", stay_until: "체류 한계", min_observe_min: "최소 관측(분)" };
  const goal = { milky_way: "은하수", meteor: "유성우", stars: "별 관측", moon_ok: "달빛 무관" };
  const chips = [];
  for (const [group, fields] of Object.entries(cond || {})) {
    for (const [k, v] of Object.entries(fields)) {
      const val = k === "goal" ? goal[v] || v : Array.isArray(v) ? v.map(fmt.md).join(", ") : v;
      chips.push(`<span class="chip">${esc(group)} · ${esc(label[k] || k)} <b>${esc(val)}</b></span>`);
    }
  }
  return chips.length ? `<div class="chips">${chips.join("")}</div>` : "";
}

function addMinutes(s, min) {
  const d = new Date(s);
  d.setMinutes(d.getMinutes() + min);
  const p = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}`;
}

function candidateCard(c, recommended) {
  const t = c.travel || {};
  const rows = [
    ["밤", `${fmt.md(c.night)} 밤 (${esc(c.goal_label)})`],
    ["관측", c.observe ? `${fmt.range(c.observe)} · <b>${c.observe_minutes}분</b>` : "-"],
    ["어두운 시간", `${fmt.hm(c.dark[0])} ~ ${fmt.hm(c.dark[1])}`],
    ["달", c.moon_up && c.moon_up.length ? c.moon_up.map((m) => `${fmt.hm(m[0])}~${fmt.hm(m[1])}`).join(", ") : "없음"],
    ["하늘", esc(c.weather?.summary || c.weather?.note || "확인 안 함")],
  ];
  if (t.back_min) rows.push(["귀가", `이동 ${t.back_min}분 → 늦어도 <b>${fmt.hm(c.leave_by)}</b> 철수`]);
  else if (c.leave_by) rows.push(["철수 시한", fmt.hm(c.leave_by)]);
  if (c.site.distance_km) rows.push(["거리", `직선 ${c.site.distance_km}km`]);
  if (c.busy && c.busy.length) rows.push(["내 일정", c.busy.map((b) => `${esc(b.title)} ${fmt.hm(b.start)}~${fmt.hm(b.end)}`).join(", ")]);
  const reasons = [...(c.reasons || []), ...(c.notes || [])];
  const div = document.createElement("div");
  div.className = `card ${c.status}`;
  div.innerHTML = `
    <div class="title">
      ${c.no ? `<span class="no">${c.no}.</span>` : ""}
      ${c.site.url ? `<a href="${esc(c.site.url)}" target="_blank" rel="noopener">${esc(c.site.name)}</a>` : esc(c.site.name)}
      <div class="right">
        ${c.round ? `<span class="badge replan">재계획 ${c.round}회차</span>` : ""}
        <span class="badge ${c.status}">${STATUS[c.status]}</span>
        ${recommended ? `<button class="save">저장</button>` : ""}
      </div>
    </div>
    <dl class="rows">${rows.map(([k, v]) => `<dt>${k}</dt><dd>${v}</dd>`).join("")}</dl>
    ${c.site.address ? `<div class="reason">📍 ${esc(c.site.address)}</div>` : ""}
    ${reasons.map((r) => `<div class="reason">· ${esc(r)}</div>`).join("")}`;
  const btn = div.querySelector(".save");
  if (btn) btn.onclick = () => savePlan(c, btn);
  return div;
}

async function savePlan(c, btn) {
  const t = c.travel || {};
  const body = {
    title: `${c.site.name} ${c.night} 관측`,
    site_name: c.site.name, site_address: c.site.address, site_lat: c.site.lat, site_lon: c.site.lon, site_url: c.site.url,
    night_date: c.night, observe_start: c.observe[0], observe_end: c.observe[1],
    depart_at: t.go_min ? addMinutes(c.observe[0], -t.go_min) : null,
    return_at: t.back_min ? addMinutes(c.observe[1], t.back_min) : null,
    goal: c.goal, status: c.status,
    basis: { dark: c.dark, moon_up: c.moon_up, weather: c.weather?.summary, travel: t, leave_by: c.leave_by, candidate_id: c.candidate_id },
  };
  btn.disabled = true;
  try {
    const r = await api("POST", "/api/plans", body);
    if (r.overlaps.length) {
      toast(`계획 #${r.plan.id} 저장됨<br>⚠ 같은 날 시간이 겹치는 계획: ${r.overlaps.map((o) => `#${o.id} ${esc(o.title)}`).join(", ")}`, "warn");
    } else {
      toast(`계획 #${r.plan.id} 저장됨 — <a href="plans.html">계획 관리</a>에서 확인`);
    }
    btn.textContent = "저장됨";
  } catch (e) {
    toast(esc(e.message), "err");
    btn.disabled = false;
  }
}

function toolFailureSummary(errors) {
  if (!errors || !errors.length) return "";
  const groups = {};
  for (const e of errors) {
    const key = `${TOOL_LABEL[e.tool] || e.tool || e.step} · ${e.code}`;
    groups[key] = (groups[key] || 0) + 1;
  }
  return `<div class="reason">⚠ Tool 실패(나머지 단계는 계속 진행): ${Object.entries(groups)
    .map(([k, n]) => `${esc(k)}${ERROR_HINT[k.split(" · ")[1]] ? ` (${esc(ERROR_HINT[k.split(" · ")[1]])})` : ""}${n > 1 ? ` ×${n}` : ""}`).join(", ")}</div>`;
}

function renderResult(r) {
  sessionId = r.session_id;
  store.set("sessionId", sessionId);
  updateSessionLabel();
  const st = RUN_STATUS[r.status];
  const meta = [
    st ? `<span class="badge ${st[1]}">${st[0]}</span>` : "",
    r.replan_count ? `<span class="badge replan">재계획 ${r.replan_count}회</span>` : "",
  ].join(" ");
  const msg = addMsg("bot", `<div class="bubble">${md(r.reply)}${toolFailureSummary(r.errors)}${r.intent === "PLAN" ? conditionChips(r.conditions) : ""}</div>
    <div class="meta">${meta}</div>`);
  const rec = r.candidates.filter((c) => c.no).sort((a, b) => a.no - b.no);
  const others = r.candidates.filter((c) => !c.no);
  if (rec.length || others.length) {
    const box = document.createElement("div");
    box.className = "cards";
    rec.forEach((c) => box.appendChild(candidateCard(c, true)));
    if (others.length) {
      const det = document.createElement("details");
      det.className = "excluded";
      det.innerHTML = `<summary>제외·기타 후보 ${others.length}개 (사유 보기)</summary>`;
      const inner = document.createElement("div");
      inner.className = "cards";
      others.forEach((c) => inner.appendChild(candidateCard(c, false)));
      det.appendChild(inner);
      box.appendChild(det);
    }
    msg.appendChild(box);
  }
  $metrics.innerHTML = `<span>소요 <b>${fmt.ms(r.metrics.elapsed_ms)}</b></span><span>LLM <b>${r.metrics.llm_calls}</b>회</span>`
    + `<span>Tool <b>${r.metrics.tool_calls}</b>회</span><span>재계획 <b>${r.replan_count}</b>회</span>`;
  $messages.scrollTop = $messages.scrollHeight;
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
        let text = `처리 중: ${NODE_LABEL[node] || "준비"}`;
        if (obj.type === "tool_call") text += ` — ${TOOL_LABEL[obj.payload.tool] || obj.payload.tool}`;
        if (obj.type === "replan") text = `재계획 ${obj.payload.replan_count}회: ${obj.payload.strategy_label}`;
        $progressText.textContent = text;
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
  if (busy || !message.trim()) return;
  busy = true;
  $send.disabled = true;
  addMsg("user", `<div class="bubble">${esc(message)}</div>`);
  $input.value = "";
  timeline.clear();
  $metrics.innerHTML = "";
  $progress.hidden = false;
  $progressText.textContent = "처리 중…";
  try {
    let r;
    try {
      r = await sendStream(message);
    } catch (e) {
      if (e.status === 0 || e instanceof TypeError) throw new ApiError("서버에 연결할 수 없어요. 백엔드가 실행 중인지 확인해 주세요.", 0);
      // 스트리밍이 안 되면 일반 요청으로 다시
      r = await api("POST", "/api/chat", { session_id: sessionId, message });
      timeline.render(r.trace);
    }
    renderResult(r);
  } catch (e) {
    addMsg("bot", `<div class="bubble">⚠ ${esc(e.message)}</div>`);
  } finally {
    busy = false;
    $send.disabled = false;
    $progress.hidden = true;
    $input.focus();
  }
}

document.getElementById("composer").addEventListener("submit", (e) => { e.preventDefault(); send($input.value); });
$input.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); send($input.value); }
});
document.getElementById("new-session").onclick = () => {
  sessionId = null;
  store.del("sessionId");
  updateSessionLabel();
  $messages.querySelectorAll(".msg").forEach((m, i) => { if (i > 0) m.remove(); });
  timeline.clear();
  $metrics.innerHTML = "";
};
const $examples = document.getElementById("examples");
EXAMPLES.forEach((t) => {
  const b = document.createElement("button");
  b.type = "button";
  b.textContent = t.length > 34 ? t.slice(0, 34) + "…" : t;
  b.title = t;
  b.onclick = () => send(t);
  $examples.appendChild(b);
});
updateSessionLabel();
