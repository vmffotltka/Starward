// 실행 로그 화면 (F3014, F3019): 세션 목록 → 요청별 이벤트를 실행 순서대로. 삭제만 가능 (수정 없음)
renderHeader("logs");

const $sessions = document.getElementById("sessions");
const $detail = document.getElementById("detail");
const $delete = document.getElementById("delete");
const $count = document.getElementById("count");
let selected = null;

async function loadSessions() {
  try {
    const list = await api("GET", "/api/logs");
    $count.textContent = `${list.length}개`;
    if (!list.length) {
      $sessions.innerHTML = `<div class="empty">저장된 실행 로그가 없어요.</div>`;
      return;
    }
    $sessions.innerHTML = "";
    list.forEach((s) => {
      const div = document.createElement("div");
      div.className = `list-item ${s.session_id === selected ? "active" : ""}`;
      div.innerHTML = `<div class="t">${esc(s.title || "(제목 없음)")}</div>
        <div class="s">${fmt.dt(s.last_active_at)} · 요청 ${s.run_count}건 · 이벤트 ${s.event_count}건
          ${s.replan_total ? ` · <span style="color:var(--replan)">재계획 ${s.replan_total}회</span>` : ""}</div>
        <div class="s">세션 ${esc(s.session_id)}</div>`;
      div.onclick = () => openSession(s.session_id);
      $sessions.appendChild(div);
    });
  } catch (e) {
    $sessions.innerHTML = `<div class="empty">⚠ ${esc(e.message)}</div>`;
  }
}

function evaluationHtml(ev) {
  if (!ev) return `<div class="tl-item" style="margin:6px 0">🔎 로깅 Agent 판정: <span class="k">아직 없음</span></div>`;
  const cls = ev.verdict === "정상" ? "ok" : ev.verdict === "이상" ? "fail" : "unknown_weather";
  const warns = (ev.result.warnings || []).map((w) => `<div class="k">· ${esc(w.label)}</div>`).join("");
  const unknown = (ev.result.unknown_rules || []).length ? `<div class="k">판정 불가 규칙: ${esc(ev.result.unknown_rules.join(", "))}</div>` : "";
  const reason = ev.result.reason ? `<div class="k">${esc(ev.result.reason)}</div>` : "";
  const d = ev.diagnosis;
  const diag = d ? (d.ok
    ? `<div style="margin-top:4px">🩺 <b>LLM 진단</b> (${esc(d.side || "-")}): ${esc(d.diagnosis)}</div>`
    : `<div class="k">🩺 LLM 진단 실패 (${esc(d.error)}) — 판정은 유지</div>`) : "";
  return `<div class="tl-item ${ev.verdict === "이상" ? "warn" : ""}" style="margin:6px 0">
    🔎 로깅 Agent 판정(규칙): <span class="badge ${cls}">${esc(ev.verdict)}</span> 경고 ${ev.warning_count}건
    ${warns}${unknown}${reason}${diag}</div>`;
}

async function openSession(id) {
  selected = id;
  $delete.hidden = false;
  document.querySelectorAll("#sessions .list-item").forEach((el) => el.classList.toggle("active", el.textContent.includes(id)));
  $detail.innerHTML = `<div class="empty">불러오는 중…</div>`;
  try {
    const s = await api("GET", `/api/logs/${id}`);
    $detail.innerHTML = "";
    s.runs.forEach((run, i) => {
      const block = document.createElement("div");
      block.className = "run-block";
      const end = run.events.find((e) => e.type === "run_end");
      const m = end ? end.payload : {};
      block.innerHTML = `<div class="head"><span class="badge ${run.status === "error" ? "fail" : "ok"}">${i + 1}</span>
          <span class="q">${esc(run.user_message)}</span>
          ${run.replan_count ? `<span class="badge replan">재계획 ${run.replan_count}회</span>` : ""}</div>
        <div class="metrics">상태 <b>${esc(run.status || "-")}</b> · 소요 <b>${fmt.ms(m.elapsed_ms)}</b> · LLM <b>${m.llm_calls ?? "-"}</b>회
          · Tool <b>${m.tool_calls ?? "-"}</b>회 · 이벤트 <b>${run.events.length}</b>건 · ${fmt.dt(run.started_at)}</div>
        ${evaluationHtml(run.evaluation)}
        <div class="tl"></div>
        <details style="margin-top:6px"><summary class="s" style="color:var(--muted);cursor:pointer">원본 이벤트 JSON (${run.events.length}건)</summary>
          <pre style="white-space:pre-wrap;font-size:11px;color:var(--muted);max-height:360px;overflow:auto">${esc(run.events.map((e) =>
            `#${e.seq} ${e.ts} ${e.type}${e.node ? " [" + e.node + "]" : ""} ${JSON.stringify(e.payload)}`).join("\n"))}</pre></details>`;
      new Timeline(block.querySelector(".tl")).render(run.events);
      $detail.appendChild(block);
    });
  } catch (e) {
    $detail.innerHTML = `<div class="empty">⚠ ${esc(e.message)}</div>`;
  }
}

$delete.onclick = async () => {
  if (!selected || !confirm("이 세션의 실행 로그를 삭제할까요?")) return;
  try {
    await api("DELETE", `/api/logs/${selected}`);
    toast("실행 로그 삭제됨");
    selected = null;
    $delete.hidden = true;
    $detail.innerHTML = `<div class="empty">왼쪽에서 세션을 고르세요.</div>`;
    loadSessions();
  } catch (e) { toast(esc(e.message), "err"); }
};
document.getElementById("reload").onclick = loadSessions;
loadSessions();
