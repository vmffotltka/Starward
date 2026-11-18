// 실행 기록 화면 (F3014, F3019, F3020): 세션 목록 → 요청 탭 → 판정·단계·이벤트. 삭제만 가능 (수정 없음)
renderHeader("logs");

const $sessions = document.getElementById("sessions");
const $detail = document.getElementById("detail");
const $count = document.getElementById("count");
let selected = null;
let session = null;
let runIdx = 0;

function emptyDetail(text) {
  $detail.innerHTML = `<div class="empty" style="margin-top:12vh">${icon("log")}<br>${text}</div>`;
}

async function loadSessions() {
  try {
    const list = await api("GET", "/api/logs");
    $count.textContent = list.length ? `${list.length}` : "";
    if (!list.length) {
      $sessions.innerHTML = `<div class="empty">저장된 실행 기록이 없어요.</div>`;
      return emptyDetail("플래너에서 요청을 보내면 여기에 기록돼요.");
    }
    $sessions.innerHTML = `<div class="list">${list.map((s) => `
      <button class="row ${s.session_id === selected ? "on" : ""}" data-id="${esc(s.session_id)}">
        <div class="t" style="font-weight:600">${esc(s.title || "(제목 없음)")}</div>
        <div class="s"><span class="mono">${fmt.dt(s.last_active_at)}</span> · 요청 ${s.run_count} · 이벤트 ${s.event_count}
          ${s.replan_total ? ` · <span style="color:var(--replan)">재계획 ${s.replan_total}</span>` : ""}</div>
      </button>`).join("")}</div>`;
    $sessions.querySelectorAll(".row").forEach((b) => (b.onclick = () => openSession(b.dataset.id)));
    if (!selected) openSession(list[0].session_id);
  } catch (e) {
    $sessions.innerHTML = `<div class="empty">${esc(e.message)}</div>`;
  }
}

function verdictHtml(ev) {
  if (!ev) return `<div class="verdict none"><b style="color:var(--muted)">판정 대기</b><span style="color:var(--muted)">로깅 Agent 가 아직 이 실행을 판정하지 않았어요.</span></div>`;
  const cls = ev.verdict === "정상" ? "ok" : ev.verdict === "이상" ? "fail" : "unknown_weather";
  const warns = (ev.result.warnings || []).map((w) => `<div>· ${esc(w.label)}</div>`).join("");
  const unknown = (ev.result.unknown_rules || []).length ? `<div style="color:var(--muted)">판정 불가 규칙: ${esc(ev.result.unknown_rules.join(", "))}</div>` : "";
  const reason = ev.result.reason ? `<div style="color:var(--muted)">${esc(ev.result.reason)}</div>` : "";
  const d = ev.diagnosis;
  const diag = d ? (d.ok
    ? `<div style="margin-top:6px"><span class="tag llm" style="font-family:var(--mono);font-size:10px;padding:1px 5px;border-radius:4px;background:rgba(143,203,255,.16);color:var(--sky)">LLM 진단</span> <b>${esc(d.side || "-")}</b> — ${esc(d.diagnosis)}</div>`
    : `<div style="color:var(--muted)">LLM 진단 실패 (${esc(d.error)}) — 판정은 유지</div>`) : "";
  return `<div class="verdict ${ev.verdict === "이상" ? "warn" : ev.verdict === "정상" ? "" : "none"}">
    <span class="badge ${cls}">${esc(ev.verdict)}</span>
    <div style="flex:1"><b>로깅 Agent 판정 (규칙)</b> · 경고 <span class="mono">${ev.warning_count}</span>건${warns}${unknown}${reason}${diag}</div></div>`;
}

async function openSession(id) {
  selected = id;
  runIdx = 0;
  $sessions.querySelectorAll(".row").forEach((el) => el.classList.toggle("on", el.dataset.id === id));
  $detail.innerHTML = `<div class="empty">불러오는 중</div>`;
  try {
    session = await api("GET", `/api/logs/${encodeURIComponent(id)}`);
    renderSession();
  } catch (e) {
    $detail.innerHTML = `<div class="empty">${esc(e.message)}</div>`;
  }
}

function renderSession() {
  const s = session;
  $detail.innerHTML = `
    <div class="eyebrow">Session · <span style="text-transform:none">${esc(s.session_id)}</span></div>
    <div class="detail-head" style="margin-top:6px">
      <h2 style="font-size:22px">${esc(s.title || "(제목 없음)")}</h2>
      <div class="right"><button class="sm danger" id="del">이 세션 기록 삭제</button></div>
    </div>
    <div class="run-tabs" style="margin-top:16px">${s.runs.map((r, i) =>
      `<button class="${i === runIdx ? "on" : ""}" data-i="${i}"><span class="mono">${i + 1}</span> ${esc((r.user_message || "").slice(0, 18))}${(r.user_message || "").length > 18 ? "…" : ""}</button>`).join("")}</div>
    <div id="run"></div>`;
  $detail.querySelectorAll(".run-tabs button").forEach((b) => (b.onclick = () => { runIdx = Number(b.dataset.i); renderSession(); }));
  document.getElementById("del").onclick = deleteSession;
  renderRun(s.runs[runIdx]);
}

function renderRun(run) {
  const box = document.getElementById("run");
  if (!run) return;
  const end = run.events.find((e) => e.type === "run_end");
  const m = end ? end.payload : {};
  box.innerHTML = `
    <div style="margin:18px 0 10px;font-size:15px"><b>요청</b> · ${esc(run.user_message)}</div>
    <div class="metrics" style="margin-bottom:14px">
      <span>상태 <b>${esc(run.status || "-")}</b></span><span>소요 <b>${fmt.ms(m.elapsed_ms)}</b></span>
      <span>LLM <b>${m.llm_calls ?? "-"}</b></span><span>Tool <b>${m.tool_calls ?? "-"}</b></span>
      <span>재계획 <b>${run.replan_count}</b></span><span>이벤트 <b>${run.events.length}</b></span><span>${fmt.dt(run.started_at)}</span>
    </div>
    ${verdictHtml(run.evaluation)}
    <div class="section-label">실행 단계</div>
    <div class="stepper" id="run-stepper" style="padding:0 0 14px;border:none"></div>
    <div id="run-tl"></div>
    <details class="raw"><summary>원본 이벤트 ${run.events.length}건 (로깅 Agent 가 저장한 그대로)</summary>
      <pre>${esc(run.events.map((e) => `#${e.seq} ${e.ts} ${e.type}${e.node ? " [" + e.node + "]" : ""} ${JSON.stringify(e.payload)}`).join("\n"))}</pre></details>`;
  new Timeline(document.getElementById("run-tl"), document.getElementById("run-stepper")).render(run.events);
}

async function deleteSession() {
  if (!selected || !confirm("이 세션의 실행 기록을 삭제할까요?")) return;
  try {
    await api("DELETE", `/api/logs/${encodeURIComponent(selected)}`);
    toast("실행 기록 삭제됨");
    selected = null;
    loadSessions();
  } catch (e) { toast(esc(e.message), "err"); }
}

document.getElementById("reload").onclick = () => { selected = null; loadSessions(); };
loadSessions();
