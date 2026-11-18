// 메인 화면: 오늘 밤 서울 하늘 (실제 API 값) + 예시 질문
renderHeader("home");

const EXAMPLES = [
  ["재계획이 일어나는 요청", "오늘이나 내일 밤 서울에서 출발해서 별 보고 새벽 2시 전엔 집에 와야 해"],
  ["관측지를 정한 요청", "오늘 밤 별마로천문대에서 별 보고 싶어. 새벽 4시까지 있을 수 있어"],
  ["유성우", "12월 쌍둥이자리 유성우 보러 가고 싶어. 서울 출발이야"],
  ["주말 계획", "이번 주 금요일이나 토요일 밤에 별 보러 가고 싶어. 서울 출발, 새벽 2시 전 귀가"],
  ["사실 조회", "오늘 서울 월몰 몇 시야?"],
  ["관측 지식", "광공해가 뭐야? 별 보는 데 왜 문제야?"],
];
document.getElementById("examples").innerHTML = EXAMPLES.map(([k, q]) =>
  `<a href="chat.html?q=${encodeURIComponent(q)}"><span class="eyebrow">${esc(k)}</span>${esc(q)}</a>`).join("");

async function loadTonight() {
  const grid = document.getElementById("tn-grid");
  try {
    const r = await api("GET", "/api/sky/tonight");
    document.getElementById("tn-eyebrow").textContent = `Tonight · ${r.place} · ${fmt.day(r.date)}`;
    const n = r.night;
    if (!n) throw new ApiError(r.errors[0] || "출몰시각을 불러오지 못했어요", 0);
    const sm = n.sun_moon || {};
    const moonless = n.windows.length ? `${fmt.hm(n.windows[0][0])}–${fmt.hm(n.windows[n.windows.length - 1][1])}` : "없음";
    const cells = [
      ["어두워지는 시각", fmt.hm(n.dark_start)], ["밝아지는 시각", fmt.hm(n.dark_end)], ["달 없는 시간", moonless],
      ["월출", fmt.hm(sm.moonrise || sm.next_moonrise)], ["월몰", fmt.hm(sm.moonset || sm.next_moonset)], ["일몰", fmt.hm(sm.sunset)],
    ];
    grid.innerHTML = cells.map(([k, v]) => `<div class="cell"><div class="k">${k}</div><div class="v">${esc(v)}</div></div>`).join("");
    document.getElementById("tn-ribbon").innerHTML = nightRibbon({
      night: r.date, dark: [n.dark_start, n.dark_end], moon: n.moon_up,
      observe: n.windows.length ? n.windows[0] : null, hours: r.hours,
    });
    // 어두운 시간 안의 맑은 시간 수 (예보가 있는 시간만 센다 — 없는 시간은 판단하지 않음)
    const ds = new Date(n.dark_start).getTime(), de = new Date(n.dark_end).getTime();
    const inDark = r.hours.filter(([at]) => { const t = new Date(at).getTime(); return t >= ds - 3600e3 && t < de; });
    const clear = inDark.filter(([, s]) => s === "clear").length;
    document.getElementById("tn-verdict").innerHTML = r.hours.length
      ? `어두운 시간 중 예보가 있는 <b>${inDark.length}시간</b> 가운데 <b>${clear}시간</b>이 맑음 예보예요. 달이 진 뒤인 <b class="mono">${moonless}</b>가 가장 어두워요.`
      : "오늘 밤 예보를 아직 불러오지 못했어요. 어두운 시간과 달 시각만 표시했어요.";
  } catch (e) {
    grid.innerHTML = `<div class="cell" style="grid-column:1/-1"><div class="k">불러오지 못함</div><div class="v" style="font-size:14px;font-family:var(--font)">${esc(e.message)}</div></div>`;
  }
}
loadTonight();
