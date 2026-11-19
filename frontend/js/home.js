// 메인 화면: 오늘 밤 하늘 (실제 API 값 + 볼거리 계산) + 예시 질문. 기본은 서울, '내 위치로 보기'로 바꿀 수 있다
renderHeader("home");

const EXAMPLES = [
  ["재계획이 일어나는 요청", "오늘이나 내일 밤 서울에서 출발해서 별 보고 새벽 2시 전엔 집에 와야 해", "var(--amber)"],
  ["관측지를 정한 요청", "오늘 밤 별마로천문대에서 별 보고 싶어. 새벽 4시까지 있을 수 있어", "var(--gold)"],
  ["볼거리", "오늘 밤 서울에서 볼 수 있는 행성이랑 별자리 알려줘", "var(--violet)"],
  ["유성우", "12월 쌍둥이자리 유성우 보러 가고 싶어. 서울 출발이야", "var(--sky)"],
  ["사실 조회", "오늘 서울 월몰 몇 시야?", "var(--teal)"],
  ["관측 지식", "광공해가 뭐야? 별 보는 데 왜 문제야?", "var(--rose)"],
];
document.getElementById("examples").innerHTML = EXAMPLES.map(([k, q, c]) =>
  `<a href="chat.html?q=${encodeURIComponent(q)}" style="--c:${c}"><span class="eyebrow">${esc(k)}</span>${esc(q)}</a>`).join("");

const SEOUL = { lat: 37.5665, lon: 126.978, name: "서울" };

async function loadTonight(place = SEOUL) {
  const grid = document.getElementById("tn-grid");
  document.getElementById("tn-title").textContent = `오늘 밤 ${place.name} 하늘`;
  try {
    const r = await api("GET", `/api/sky/tonight?lat=${place.lat}&lon=${place.lon}&name=${encodeURIComponent(place.name)}`);
    document.getElementById("tn-eyebrow").textContent = `Tonight · ${r.place} · ${fmt.day(r.date)}`;
    const n = r.night;
    if (!n) throw new ApiError(r.errors[0] || "출몰시각을 불러오지 못했어요", 0);
    const sm = n.sun_moon || {};
    const moonless = n.windows.length ? `${fmt.hm(n.windows[0][0])}–${fmt.hm(n.windows[n.windows.length - 1][1])}` : "없음";
    const cells = [
      ["어두워지는 시각", fmt.hm(n.dark_start)], ["밝아지는 시각", fmt.hm(n.dark_end)], ["달 없는 시간", moonless, "hl"],
      ["월출", fmt.hm(sm.moonrise || sm.next_moonrise)], ["월몰", fmt.hm(sm.moonset || sm.next_moonset)], ["일몰", fmt.hm(sm.sunset)],
    ];
    grid.innerHTML = cells.map(([k, v, c]) => `<div class="cell ${c || ""}"><div class="k">${k}</div><div class="v">${esc(v)}</div></div>`).join("");
    document.getElementById("tn-ribbon").innerHTML = nightRibbon({
      night: r.date, dark: [n.dark_start, n.dark_end], moon: n.moon_up,
      observe: n.windows.length ? n.windows[0] : null, hours: r.hours,
    });
    if (r.moon) {
      document.getElementById("tn-moon").innerHTML = `${moonGlyph(r.moon.illumination, r.moon.waxing)}<span>달 ${Math.round(r.moon.illumination * 100)}%</span>`;
    }
    // 어두운 시간 안의 맑은 시간 수 (예보가 있는 시간만 센다 — 없는 시간은 판단하지 않음)
    const ds = new Date(n.dark_start).getTime(), de = new Date(n.dark_end).getTime();
    const inDark = r.hours.filter(([at]) => { const t = new Date(at).getTime(); return t >= ds - 3600e3 && t < de; });
    const clear = inDark.filter(([, s]) => s === "clear").length;
    document.getElementById("tn-verdict").innerHTML = r.hours.length
      ? `어두운 시간 중 예보가 있는 <b>${inDark.length}시간</b> 가운데 <b>${clear}시간</b>이 맑음 예보예요. 달이 진 뒤인 <b class="mono">${moonless}</b>가 가장 어두워요.`
      : "오늘 밤 예보를 아직 불러오지 못했어요. 어두운 시간과 달 시각만 표시했어요.";
    const $more = document.getElementById("tn-more");
    if (r.targets.length) {
      $more.hidden = false;
      $more.innerHTML = `${r.targets.slice(0, 4).map((t) => skyThumb(t, "mini")).join("")}<span>오늘 밤 볼거리 <b>${r.targets.length}</b>개 · 하늘 지도 보기</span>${icon("down")}`;
    }
    document.getElementById("sky-title").textContent = `오늘 밤 ${place.name} 하늘에서 볼 수 있는 것`;
    document.getElementById("sky-gallery").innerHTML = targetCards(r.targets, 9);
    skyChart(document.getElementById("sky-chart"), { lat: place.lat, lon: place.lon, start: n.dark_start, end: n.dark_end, bodies: r.bodies, targets: r.targets });
    const q = `오늘 밤 ${place.name}에서 출발해서 별 보러 가고 싶어. 새벽 2시 전엔 집에 와야 해`;
    document.getElementById("tn-plan").href = `chat.html?q=${encodeURIComponent(q)}`;
  } catch (e) {
    grid.innerHTML = `<div class="cell" style="grid-column:1/-1"><div class="k">불러오지 못함</div><div class="v" style="font-size:14px;font-family:var(--font)">${esc(e.message)}</div></div>`;
  }
}

const $loc = document.getElementById("tn-locate");
$loc.onclick = () => {
  if (!navigator.geolocation) return toast("이 브라우저는 위치 정보를 지원하지 않아요", "warn");
  $loc.disabled = true;
  $loc.textContent = "위치 확인 중";
  navigator.geolocation.getCurrentPosition(async (pos) => {
    const lat = Number(pos.coords.latitude.toFixed(4)), lon = Number(pos.coords.longitude.toFixed(4));
    let name = "내 위치";
    try { name = (await api("GET", `/api/geo/region?lat=${lat}&lon=${lon}`)).name; } catch { /* 이름 없이 좌표로 계산 */ }
    await loadTonight({ lat, lon, name });
    $loc.textContent = "서울로 보기";
    $loc.disabled = false;
    $loc.onclick = () => location.reload();
  }, () => {
    toast("위치 권한이 없어 서울 기준으로 보여 드려요", "warn");
    $loc.textContent = "내 위치로 보기";
    $loc.disabled = false;
  }, { timeout: 10000, maximumAge: 600000 });
};
loadTonight();

// 사진 저작자·라이선스 (docs/image_sources.md 와 같은 내용)
document.getElementById("credit-link").onclick = async (e) => {
  e.preventDefault();
  await SKY.ready;
  const rows = Object.values(SKY.images).map((v) => `<tr><td>${esc(v.name)}</td><td><a href="${esc(v.source)}" target="_blank" rel="noopener">${esc(v.title)}</a></td>
    <td>${esc(v.artist)}</td><td class="nowrap">${esc(v.license)}</td></tr>`).join("");
  modal({ title: "사진·자료 출처", wide: true, confirmText: "닫기", cancelText: "",
    body: `<table class="credits"><thead><tr><th>대상</th><th>파일 (위키미디어 공용)</th><th>저작자</th><th>라이선스</th></tr></thead><tbody>${rows}</tbody></table>
      <p class="dim" style="margin-top:12px">별자리 선·별 위치: d3-celestial (Olaf Frohn, BSD-3-Clause) · 행성·별 위치 계산: PyEphem</p>` });
};
