# 메인 Agent LangGraph 구조

`GRAPH.get_graph().draw_mermaid()` 출력

## 단일 Agent (AGENT_MODE=single, 필수 구조 — 명세 4.2)

```mermaid
---
config:
  flowchart:
    curve: linear
---
graph TD;
	__start__([<p>__start__</p>]):::first
	analyze(analyze)
	plan(plan)
	execute(execute)
	judge(judge)
	targets(targets)
	replan(replan)
	save(save)
	calendar(calendar)
	respond(respond)
	__end__([<p>__end__</p>]):::last
	__start__ --> analyze;
	analyze -.-> calendar;
	analyze -.-> plan;
	analyze -.-> respond;
	analyze -.-> save;
	calendar --> respond;
	execute -.-> judge;
	execute -.-> respond;
	judge -.-> replan;
	judge -.-> respond;
	judge -.-> targets;
	plan -.-> execute;
	plan -.-> respond;
	replan --> execute;
	save --> respond;
	targets --> respond;
	respond --> __end__;
	classDef default fill:#f2f0ff,line-height:1.2
	classDef first fill-opacity:0
	classDef last fill:#bfb6fc
```

## Planner·Worker (AGENT_MODE=planner_worker, 심화 F3021)

```mermaid
---
config:
  flowchart:
    curve: linear
---
graph TD;
	__start__([<p>__start__</p>]):::first
	analyze(analyze)
	planner(planner)
	worker(worker)
	verify(verify)
	judge(judge)
	targets(targets)
	replan(replan)
	save(save)
	calendar(calendar)
	respond(respond)
	__end__([<p>__end__</p>]):::last
	__start__ --> analyze;
	analyze -.-> calendar;
	analyze -. &nbsp;plan&nbsp; .-> planner;
	analyze -.-> respond;
	analyze -.-> save;
	calendar --> respond;
	judge -.-> replan;
	judge -.-> respond;
	judge -.-> targets;
	planner -.-> judge;
	planner -.-> respond;
	planner -.-> worker;
	replan --> planner;
	save --> respond;
	targets --> respond;
	verify -.-> judge;
	verify -.-> planner;
	worker -.-> respond;
	worker -.-> verify;
	respond --> __end__;
	classDef default fill:#f2f0ff,line-height:1.2
	classDef first fill-opacity:0
	classDef last fill:#bfb6fc
```
