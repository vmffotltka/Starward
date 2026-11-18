// 실행 과정 타임라인 (F3019): 실행 단계와 Tool 호출 이력을 실행 순서대로, 재계획 지점을 구분해 표시
const NODE_LABEL = {
  analyze: "요청 분석", plan: "작업 계획", execute: "Tool 실행", judge: "제약 판단",
  replan: "재계획", respond: "응답 생성", save: "계획 저장",
};
const TOOL_LABEL = {
  search_observation_sites: "관측지 검색",
  get_dark_windows: "어두운 시간(출몰시각)",
  get_astro_events: "천문현상",
  get_sky_forecast: "단기예보",
  get_drive_time: "이동 시간",
  search_astro_guide: "지식 문서 검색(RAG)",
  get_schedule: "내 일정",
  register_calendar: "캘린더 등록",
};
NODE_LABEL.calendar = "캘린더 등록";
NODE_LABEL.planner = "Planner (작업 목록)";
NODE_LABEL.worker = "Worker (Tool 수행)";
NODE_LABEL.verify = "로깅 Agent 검증";
const ERROR_HINT = {
  NO_API_KEY: "API 키가 설정되지 않음 — 서버 .env 확인",
  AUTH_ERROR: "API 키 인증 실패",
  RATE_LIMIT: "호출 한도 초과",
  NO_FORECAST: "예보 범위 밖 — 날씨는 판단하지 않음",
  NO_RESULT: "결과 없음",
  NO_ROUTE: "경로 없음",
  INVALID_INPUT: "입력값 오류",
  NETWORK_ERROR: "네트워크 오류",
  API_ERROR: "외부 API 오류",
};

class Timeline {
  constructor(root) {
    this.root = root;
    this.root.classList.add("timeline");
    this.step = null;
    this.round = 0;
    this.pendingTools = {};
  }

  clear() { this.root.innerHTML = ""; this.step = null; this.round = 0; }

  current() { return this.step ? this.step.dataset.node : null; }

  add(ev) {
    const p = ev.payload || {};
    switch (ev.type) {
      case "node_start": {
        if (this.step) this.step.classList.remove("active");
        const div = document.createElement("div");
        div.className = `tl-step active ${ev.node === "replan" ? "replan" : ""}`;
        div.dataset.node = ev.node;
        div.innerHTML = `<div class="name">${esc(NODE_LABEL[ev.node] || ev.node)}<span class="ms"></span></div>`;
        this.root.appendChild(div);
        this.step = div;
        break;
      }
      case "node_end":
        if (this.step && this.step.dataset.node === ev.node) {
          this.step.querySelector(".ms").textContent = fmt.ms(p.elapsed_ms);
          this.step.classList.remove("active");
        }
        break;
      case "tool_call":
        this.pendingTools[`${p.tool}|${JSON.stringify(p.args)}`] = p.args;
        if (p.round != null && p.round !== this.round) {
          this.round = p.round;
        }
        break;
      case "tool_result": {
        const ok = p.ok;
        const cache = p.api_calls === 0 && p.cache_hits ? `<span class="cache">캐시 재사용</span>` : `API ${p.api_calls ?? "-"}회`;
        const err = !ok ? ` — ${esc(p.error.code)}: ${esc(ERROR_HINT[p.error.code] || "")}` : "";
        this.item("tool" + (ok ? "" : " err"),
          `<details><summary><span style="color:${ok ? "var(--ok)" : "var(--fail)"}">${ok ? "✓" : "✗"}</span> <b>${esc(TOOL_LABEL[p.tool] || p.tool)}</b> <span class="tn">${esc(p.tool)}</span>`
          + ` · ${fmt.ms(p.elapsed_ms)} · ${cache}${p.round ? ` · 라운드 ${p.round}` : ""}${err}</summary>`
          + `<pre>${esc(JSON.stringify(ok ? summarizeData(p.tool, p.data) : p.error, null, 1))}</pre></details>`);
        break;
      }
      case "task_list":
        this.item("llm", `📋 Planner 작업 목록 (${p.decided_by === "llm" ? "LLM" : "규칙"}): `
          + p.tasks.map((t) => `${esc(t.task_id)} ${esc(TOOL_LABEL[t.tool] || t.tool)}`).join(" → ")
          + `<div class="k">고정 인자: ${esc(p.tasks.filter((t) => t.fixed.length).map((t) => `${t.task_id}[${t.fixed.join(",")}]`).join(" "))}</div>`
          + (p.reason ? `<div class="k">${esc(p.reason)}</div>` : ""));
        break;
      case "worker_decision":
        this.item(p.action === "retry" ? "llm" : "warn", `🛠 Worker 판단 (${p.decided_by === "llm" ? "LLM" : "규칙"}): `
          + `<b>${esc(p.action)}</b> ${p.args_patch && Object.keys(p.args_patch).length ? esc(JSON.stringify(p.args_patch)) : ""}`
          + `<div class="k">${esc(p.reason || "")}</div>`);
        break;
      case "escalation":
        this.item("warn", `⬆ Worker → Planner 보고: ${esc(TOOL_LABEL[p.tool] || p.tool)} ${esc(p.code)} — ${esc(p.reason)}`);
        break;
      case "planner_decision":
        this.item("warn", `📋 Planner 판단 (${p.decided_by === "llm" ? "LLM" : "규칙"}): <b>${esc(p.action)}</b> — ${esc(p.reason || "")}`);
        break;
      case "worker_report":
        this.item("", `📨 Worker 수행 결과: ` + p.tasks.map((t) => `${esc(t.task_id)} ${esc(t.status)}${t.retries ? `(재시도 ${t.retries})` : ""}`).join(", "));
        break;
      case "verification":
        this.item(p.verdict === "이상" ? "replan" : "", `🔎 로깅 Agent 검증: <b>${esc(p.verdict)}</b>`
          + (p.warnings.length ? ` (${esc(p.warnings.join(", "))})` : ""));
        break;
      case "fault_injected":
        this.item("tool err", `⚠ 검증용 결함 주입: ${esc(p.kind)}`);
        break;
      case "tool_reused":
        this.item("tool", `<span class="cache">↺</span> <b>${esc(TOOL_LABEL[p.tool] || p.tool)}</b> <span class="tn">${esc(p.tool)}</span> · `
          + `<span class="cache">호출 안 함 — 라운드 ${p.from_round ?? 0} 결과 재사용</span>`);
        break;
      case "evaluation_referenced":
        this.item(p.verdict === "이상" ? "warn" : "", `🔎 직전 실행에 대한 로깅 Agent 판정 참조: <b>${esc(p.verdict)}</b>`
          + (p.warnings && p.warnings.length ? ` (${esc(p.warnings.join(", "))})` : ""));
        break;
      case "llm_decision":
        this.item("llm", `🧠 LLM 판단 <b>${esc(p.kind === "intent" ? "의도" : "계획")}</b>: ${esc(Array.isArray(p.decision) ? p.decision.join(" → ") : p.decision)}`
          + (p.reason ? `<div class="k">이유: ${esc(p.reason)}</div>` : "")
          + (p.missing && p.missing.length ? `<div class="k">부족한 정보: ${esc(p.missing.join(", "))}</div>` : ""));
        break;
      case "plan_corrected":
        this.item("warn", `🛠 계획 보정(규칙): ${esc(p.fixes.join(" / "))}`);
        break;
      case "llm_call":
        if (!p.ok) this.item("tool err", `LLM 호출 실패 (${esc(p.error_code)})`);
        break;
      case "judgment":
        this.item("", `<span class="badge ${p.status}">${STATUS[p.status]}</span> ${esc(p.site)} ${fmt.md(p.night)} 밤`
          + (p.observe ? ` · ${fmt.hm(p.observe[0])}~${fmt.hm(p.observe[1])} (${p.observe_minutes}분)` : "")
          + (p.reasons && p.reasons.length ? `<div class="k">${esc(p.reasons[0])}</div>` : ""));
        break;
      case "replan":
        this.item("replan", `↻ 재계획 ${p.replan_count}회 — 원인: ${esc(p.cause_label)} → ${esc(p.strategy_label)}`);
        break;
      case "replan_stop":
        this.item("warn", p.reason === "limit"
          ? `■ 재계획 상한 도달 (${p.replan_count}회) — 중단`
          : `■ 더 바꿀 수 있는 조건이 없어 재계획 중단 (원인: ${esc(p.cause || "-")})`);
        break;
      case "llm_output_rejected":
        this.item("warn", `🛡 LLM 응답이 계산 결과와 달라 규칙 템플릿으로 대체 (${esc(p.reason)})`);
        break;
      case "origin_resolved":
        this.item("", `📍 출발지 좌표: ${esc(p.origin.name)}`);
        break;
      case "nights_from_events":
        this.item("", `☄ 천문현상 극대일로 날짜 결정: ${esc(p.nights.join(", "))}`);
        break;
      case "plan_saved":
        this.item("", `💾 계획 #${p.plan_id} 저장` + (p.overlaps.length ? ` (겹치는 계획 ${p.overlaps.length}개)` : ""));
        break;
      case "node_error":
      case "run_error":
        this.item("tool err", `내부 오류 (${esc(p.error)})`);
        break;
      default:
        break;
    }
    this.root.scrollTop = this.root.scrollHeight;
  }

  item(cls, html) {
    const target = this.step || this.root;
    const div = document.createElement("div");
    div.className = `tl-item ${cls}`;
    div.innerHTML = html;
    target.appendChild(div);
  }

  render(events) { this.clear(); events.forEach((e) => this.add(e)); }
}

function summarizeData(tool, data) {
  if (!data) return data;
  if (tool === "search_observation_sites") return data.sites.map((s) => `${s.name} (${s.distance_km ?? "-"}km)`);
  if (tool === "get_dark_windows") return data.nights.map((n) => ({ 밤: n.date, 어두운시간: [fmt.hm(n.dark_start), fmt.hm(n.dark_end)], 달: n.moon_up, 관측가능: n.windows }));
  if (tool === "get_sky_forecast") return data.hours.map((h) => `${h.at.slice(11, 16)} ${h.text}`);
  if (tool === "get_drive_time") return `${data.depart_at} 출발 → ${data.duration_min}분 (${data.distance_km}km)`;
  if (tool === "get_astro_events") return data.events.map((e) => `${e.date} ${e.time || ""} ${e.name}`);
  if (tool === "search_astro_guide") return data.hits.map((h) => `${h.title} (${h.score})`);
  if (tool === "get_schedule") return data.events.length ? data.events.map((e) => `${e.title} ${e.start}~${e.end}`) : "일정 없음";
  if (tool === "register_calendar") return `${data.event.title} ${data.event.start}`;
  return data;
}
