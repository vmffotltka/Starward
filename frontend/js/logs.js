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
    ${s.runs.length > 1 ? `<div class="run-tabs" style="margin-top:16px">${s.runs.map((r, i) =>
      `<button class="${i === runIdx ? "on" : ""}" data-i="${i}"><span class="mono">${i + 1}</span> ${esc((r.user_message || "").slice(0, 18))}${(r.user_message || "").length > 18 ? "…" : ""}</button>`).join("")}</div>` : ""}
    <div id="run"></div>`;
  $detail.querySelectorAll(".run-tabs button").forEach((b) => (b.onclick = () => { runIdx = Number(b.dataset.i); renderSession(); }));
  document.getElementById("del").onclick = deleteSession;
  renderRun(s.runs[runIdx]);
}

const RUN_LABEL = { answered: "추천 완료", partial: "조건부 추천", asked: "되물음", limit_reached: "재계획 상한", exhausted: "조건 조정 필요",
  saved: "저장됨", chat: "대화", error: "오류" };
const RUN_CLS = { answered: "ok", saved: "ok", chat: "ok", partial: "partial", asked: "unknown_weather", limit_reached: "fail", exhausted: "fail", error: "fail" };

// 실행 흐름: 단계마다 시작·끝 시각을 같은 시간 축 위 막대로 (어디서 오래 걸렸는지, 재계획으로 몇 번 돌았는지 한눈에)
function gantt(events) {
  const t = (e) => new Date(e.ts).getTime();
  const start = events.find((e) => e.type === "run_start"), end = events.find((e) => e.type === "run_end");
  if (!start || !end) return "";
  const t0 = t(start), total = Math.max(1, t(end) - t0);
  const rows = [], open = {};
  for (const e of events) {
    if (e.type === "node_start") open[e.node] = e;
    if (e.type === "node_end" && open[e.node]) {
      const s = open[e.node];
      delete open[e.node];
      const si = STAGES.findIndex(([, nodes]) => nodes.includes(e.node));
      const tools = events.filter((x) => x.type === "tool_call" && x.seq > s.seq && x.seq < e.seq).length;
      const llm = events.filter((x) => x.type === "llm_call" && x.seq > s.seq && x.seq < e.seq).length;
      rows.push({ node: e.node, si, left: ((t(s) - t0) / total) * 100, width: ((t(e) - t(s)) / total) * 100, ms: e.payload.elapsed_ms, tools, llm });
    }
  }
  const ticks = [0, 0.25, 0.5, 0.75, 1].map((f) => `<span style="left:${f * 100}%">${fmt.ms(Math.round(total * f))}</span>`).join("");
  return `<div class="gantt">${rows.map((r, i) => `
      <button class="g-row s${r.si} ${r.node === "replan" ? "replan" : ""}" data-i="${i}" title="${esc(NODE_LABEL[r.node] || r.node)} ${fmt.ms(r.ms)}">
        <span class="g-name">${esc(NODE_LABEL[r.node] || r.node)}</span>
        <span class="g-track"><i style="left:${r.left.toFixed(2)}%;width:${Math.max(0.5, r.width).toFixed(2)}%"></i></span>
        <span class="g-ms mono">${fmt.ms(r.ms)}</span>
        <span class="g-cnt">${r.tools ? `<em class="t">Tool ${r.tools}</em>` : ""}${r.llm ? `<em class="l">LLM ${r.llm}</em>` : ""}</span>
      </button>`).join("")}
      <div class="g-axis"><span class="g-name"></span><span class="g-ticks">${ticks}</span><span></span><span></span></div></div>`;
}

function renderRun(run) {
  const box = document.getElementById("run");
  if (!run) return;
  const end = run.events.find((e) => e.type === "run_end");
  const m = end ? end.payload : {};
  const results = run.events.filter((e) => e.type === "tool_result");
  const api = results.filter((e) => e.payload.api_calls > 0).length;
  const cache = results.filter((e) => e.payload.api_calls === 0 && e.payload.cache_hits).length;
  const reused = run.events.filter((e) => e.type === "tool_reused").length;
  const failed = results.filter((e) => !e.payload.ok).length;
  const ev = run.evaluation;
  const tile = (k, v, sub = "", cls = "") => `<div class="stat ${cls}"><div class="k">${k}</div><div class="v">${v}</div>${sub ? `<div class="s">${sub}</div>` : ""}</div>`;
  box.innerHTML = `
    ${session.runs.length > 1 ? `<div class="run-req">${icon("chat")}<span>${esc(run.user_message)}</span><span class="mono dim">${fmt.dt(run.started_at)}</span></div>`
      : `<div class="dim mono" style="margin:6px 0 14px;font-size:12px">${fmt.dt(run.started_at)} 요청</div>`}
    <div class="stats">
      ${tile("결과", `<span class="badge ${RUN_CLS[run.status] || "plain"}">${esc(RUN_LABEL[run.status] || run.status || "-")}</span>`)}
      ${tile("소요 시간", `<span class="mono">${fmt.ms(m.elapsed_ms)}</span>`)}
      ${tile("LLM 호출", `<span class="mono">${m.llm_calls ?? "-"}</span>`, "", "violet")}
      ${tile("Tool 호출", `<span class="mono">${m.tool_calls ?? "-"}</span>`, `API ${api} · 캐시 ${cache} · 재사용 ${reused}${failed ? ` · <span class="no">실패 ${failed}</span>` : ""}`, "teal")}
      ${tile("재계획", `<span class="mono">${run.replan_count}</span>`, "", run.replan_count ? "amber" : "")}
      ${tile("로깅 Agent 판정", ev ? `<span class="badge ${ev.verdict === "정상" ? "ok" : ev.verdict === "이상" ? "fail" : "unknown_weather"}">${esc(ev.verdict)}</span>` : `<span class="dim">대기</span>`,
        ev && ev.warning_count ? `경고 ${ev.warning_count}건` : "")}
    </div>
    ${ev && (ev.verdict !== "정상" || ev.diagnosis) ? verdictHtml(ev) : ""}
    ${(() => {   // 이 요청에서 계산한 볼거리 (get_sky_targets 결과 중 첫 번째 = 1순위 후보 또는 첫 밤)
      const tg = results.find((e) => e.payload.tool === "get_sky_targets" && e.payload.ok && e.payload.data?.targets?.length);
      return tg ? targetList(tg.payload.data.targets, { max: 6, compact: true, title: "이 요청에서 계산한 볼거리",
        sub: `${fmt.hm(tg.payload.data.window[0])}–${fmt.hm(tg.payload.data.window[1])} · get_sky_targets` }) : "";
    })()}
    <div class="section-label">실행 흐름 <span class="dim">· 막대를 누르면 아래 상세로 이동</span></div>
    ${gantt(run.events)}
    <div class="section-label">상세 <span class="dim">· Tool 호출은 단계별로 묶어 두었어요 (눌러서 펼치기)</span></div>
    <div id="run-tl"></div>
    <details class="raw"><summary>원본 이벤트 ${run.events.length}건 (로깅 Agent 가 저장한 그대로)</summary>
      <pre>${esc(run.events.map((e) => `#${e.seq} ${e.ts} ${e.type}${e.node ? " [" + e.node + "]" : ""} ${JSON.stringify(e.payload)}`).join("\n"))}</pre></details>`;
  new Timeline(document.getElementById("run-tl")).render(run.events);
  const steps = box.querySelectorAll("#run-tl .tl-step");
  box.querySelectorAll(".g-row").forEach((b) => (b.onclick = () => {
    const el = steps[Number(b.dataset.i)];
    if (!el) return;
    el.scrollIntoView({ behavior: "smooth", block: "start" });
    el.classList.add("flash");
    setTimeout(() => el.classList.remove("flash"), 1200);
  }));
}

async function deleteSession() {
  if (!selected || !(await confirmDialog("실행 기록 삭제", `이 세션의 실행 기록(요청 ${session?.runs?.length ?? "?"}건)을 삭제할까요?<br>삭제한 기록은 되돌릴 수 없어요.`))) return;
  try {
    await api("DELETE", `/api/logs/${encodeURIComponent(selected)}`);
    toast("실행 기록 삭제됨");
    selected = null;
    loadSessions();
  } catch (e) { toast(esc(e.message), "err"); }
}

document.getElementById("reload").onclick = () => { selected = null; loadSessions(); };
document.getElementById("clear-all").onclick = async () => {
  const n = $sessions.querySelectorAll(".row").length;
  if (!n) return toast("지울 실행 기록이 없어요", "warn");
  if (!(await confirmDialog("실행 기록 전체 삭제", `세션 <b>${n}개</b>의 실행 기록과 로깅 Agent 판정을 모두 삭제할까요?<br>삭제한 기록은 되돌릴 수 없어요. 플래너의 대화 목록과 저장한 계획은 그대로 남아요.`, "모두 삭제"))) return;
  try {
    const r = await api("DELETE", "/api/logs");
    toast(`실행 기록 ${r.deleted}개 세션 삭제됨`);
    selected = null;
    loadSessions();
  } catch (e) { toast(esc(e.message), "err"); }
};
loadSessions();
