// 하늘 시뮬레이터: 그 장소·그 밤에 지평선에 서서 올려다본 하늘.
// - 별(6등급까지)·별자리·은하수: d3-celestial 좌표 / 해·달·행성: /api/sky/sim (PyEphem, 30분 간격) / 구름: 기상청 단기예보(시간별)
// - "실제로 보이는가": 하늘 밝기(광공해 단계) · 달빛 · 박명 · 지평선 대기 감쇠로 맨눈 한계 등급을 계산해 그보다 어두운 별은 그리지 않는다
const SIM_QUALITY = [[8, "도심"], [6, "도시 외곽"], [5, "교외"], [3, "시골"], [2, "아주 어두운 곳"]];
const BORTLE_LIMIT = { 1: 7.2, 2: 6.9, 3: 6.5, 4: 6.1, 5: 5.6, 6: 5.1, 7: 4.6, 8: 4.1, 9: 3.6 };
const CLOUD_DENSITY = { clear: 0.06, partly: 0.45, cloudy: 0.85, rain: 0.97 };
const DIRS8 = [["북", 0], ["북동", 45], ["동", 90], ["남동", 135], ["남", 180], ["남서", 225], ["서", 270], ["북서", 315]];
const PLANET_KO = { mercury: "수성", venus: "금성", mars: "화성", jupiter: "목성", saturn: "토성", uranus: "천왕성" };
const PLANET_COLOR = { mercury: "#d9c8b0", venus: "#fff6d8", mars: "#ff9a6a", jupiter: "#ffe7c2", saturn: "#f1d79a", uranus: "#bfeaf0" };

// 출발지에서 관측지까지 거리로 하늘 밝기(광공해) 단계를 어림한다 — 확인할 수 없는 값이라 화면에 '추정'으로 표시
function guessBortle(distanceKm) {
  if (distanceKm == null) return 5;
  return distanceKm < 10 ? 7 : distanceKm < 30 ? 5 : distanceKm < 60 ? 4 : 3;
}

const _simCache = new Map();
function fetchSim(lat, lon, date, name) {
  const k = `${Number(lat).toFixed(3)},${Number(lon).toFixed(3)},${date}`;
  if (!_simCache.has(k)) _simCache.set(k, api("GET", `/api/sky/sim?lat=${lat}&lon=${lon}&date=${date}&name=${encodeURIComponent(name || "관측지")}`));
  return _simCache.get(k);
}

function mulberry(seed) {
  return () => { seed |= 0; seed = (seed + 0x6d2b79f5) | 0; let t = Math.imul(seed ^ (seed >>> 15), 1 | seed); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
}
const lerp = (a, b, f) => a + (b - a) * f;
const mix = (c1, c2, f) => c1.map((v, i) => Math.round(lerp(v, c2[i], f)));
const rgb = (c, a = 1) => `rgba(${c[0]},${c[1]},${c[2]},${a})`;

// 맨눈 한계보다 어두운 6~8등급 별 (은하수 알갱이 · 사진 모드). 시뮬레이터를 처음 열 때만 받는다
let _faintP = null;
const loadFaint = () => (_faintP ||= fetch("data/sky_faint.json").then((r) => r.json()).catch(() => []));

// 밤하늘 페이지 주소 (같은 장소·밤·시각·대상으로)
function skyPageUrl(o) {
  const q = new URLSearchParams({ lat: o.lat, lon: o.lon, date: o.date, name: o.name || "" });
  if (o.at) q.set("at", o.at);
  if (o.focus?.key) q.set("focus", o.focus.key);
  if (o.focus?.name) q.set("fname", o.focus.name);
  if (o.bortle) q.set("b", o.bortle);
  return `sky.html?${q}`;
}

// opts: {lat, lon, date, name, at, focus:{key?, name, ra?, dec?}, bortle, bortleNote, photo}
// host 를 주면 그 안에 붙는다(밤하늘 페이지). 없으면 화면 전체를 덮는 창. 돌려주는 값: {destroy()}
async function openSkySim(opts, host = null) {
  await SKY.ready;
  if (!SKY.data) return toast("별 자료를 불러오지 못했어요", "err");
  const faint = await loadFaint();
  const wrap = document.createElement("div");
  wrap.className = host ? "sim embedded" : "sim";
  wrap.innerHTML = `<canvas></canvas>
    <div class="sim-top">
      <div class="sim-title"><b>${esc(opts.name || "관측지")}</b><span>${fmt.day(opts.date)} 밤 · 하늘 시뮬레이터</span></div>
      <div class="sim-info" id="sim-info">하늘을 계산하는 중</div>
      ${host ? "" : `<a class="btn sm sim-page" href="${esc(skyPageUrl(opts))}">전체 페이지로 ↗</a><button class="quiet sim-x" aria-label="닫기">✕</button>`}
    </div>
    <div class="sim-bottom">
      <button class="sm gold" id="sim-play">▶ 재생</button>
      <span class="mono sim-time" id="sim-time">--:--</span>
      <input type="range" id="sim-range" aria-label="시각">
      <select id="sim-speed" aria-label="재생 속도"><option value="120">2분/초</option><option value="600" selected>10분/초</option><option value="1800">30분/초</option></select>
      <div class="sim-toggles">
        <label><input type="checkbox" data-t="lines" checked>별자리</label>
        <label><input type="checkbox" data-t="names" checked>이름</label>
        <label><input type="checkbox" data-t="milky" checked>은하수</label>
        <label><input type="checkbox" data-t="clouds" checked>구름</label>
      </div>
      <select id="sim-quality" aria-label="하늘 밝기">${SIM_QUALITY.map(([b, l]) => `<option value="${b}">${l} 하늘</option>`).join("")}</select>
      <div class="seg" role="group" aria-label="보기 방식"><button type="button" data-m="eye" class="on">맨눈</button><button type="button" data-m="photo">사진 느낌</button></div>
      ${opts.focus ? `<button class="sm" id="sim-focus">${icon("scope")} ${esc(opts.focus.name)} 보기</button>` : ""}
    </div>
    <div class="sim-hint">끌어서 둘러보기 · 휠로 확대/축소 · ← → 시간</div>`;
  (host || document.body).appendChild(wrap);
  if (!host) document.body.style.overflow = "hidden";
  let photo = !!opts.photo;
  const canvas = wrap.querySelector("canvas"), ctx = canvas.getContext("2d");
  const $info = wrap.querySelector("#sim-info"), $time = wrap.querySelector("#sim-time"), $range = wrap.querySelector("#sim-range");
  const $play = wrap.querySelector("#sim-play"), $speed = wrap.querySelector("#sim-speed"), $q = wrap.querySelector("#sim-quality");
  const show = { lines: true, names: true, milky: true, clouds: true };
  let bortle = opts.bortle || 5;
  $q.value = String(SIM_QUALITY.reduce((a, [b]) => (Math.abs(b - bortle) < Math.abs(a - bortle) ? b : a), 5));
  bortle = Number($q.value);

  let D;
  try { D = await fetchSim(opts.lat, opts.lon, opts.date, opts.name); } catch (e) { $info.textContent = e.message; return; }
  const T0 = new Date(D.start).getTime(), T1 = new Date(D.end).getTime();
  let t = opts.at ? new Date(opts.at).getTime() : D.dark[0] ? new Date(D.dark[0]).getTime() + 3600e3 : (T0 + T1) / 2;
  t = Math.min(T1, Math.max(T0, t));
  $range.min = 0; $range.max = Math.round((T1 - T0) / 60000); $range.step = 5; $range.value = Math.round((t - T0) / 60000);

  let W = 0, H = 0, DPR = 1, yaw = 180, pitch = 25, fov = 100, playing = false, dirty = true, raf = 0, last = performance.now();
  const resize = () => {
    DPR = Math.min(window.devicePixelRatio || 1, 2);
    W = wrap.clientWidth; H = wrap.clientHeight;
    canvas.width = W * DPR; canvas.height = H * DPR;
    canvas.style.width = W + "px"; canvas.style.height = H + "px";
    ctx.setTransform(DPR, 0, 0, DPR, 0, 0);
    dirty = true;
  };
  resize();

  // ---- 시각 t 의 천체 위치 (궤도 자료는 30분 간격 → 사이는 선형 보간)
  const trackAt = (tm) => {
    const tr = D.track;
    let i = tr.findIndex((r) => new Date(r.at).getTime() > tm) - 1;
    if (i < 0) i = tm <= new Date(tr[0].at).getTime() ? 0 : tr.length - 2;
    const a = tr[i], b = tr[Math.min(i + 1, tr.length - 1)];
    const ta = new Date(a.at).getTime(), tb = new Date(b.at).getTime();
    const f = tb > ta ? Math.min(1, Math.max(0, (tm - ta) / (tb - ta))) : 0;
    const L = (p, q) => { let d = q[0] - p[0]; if (d > 180) d -= 360; if (d < -180) d += 360; return [(p[0] + d * f + 360) % 360, lerp(p[1], q[1], f)]; };
    const planets = {};
    for (const k of Object.keys(a.planets)) planets[k] = [...L(a.planets[k], b.planets[k]), a.planets[k][2]];
    return { sun: L(a.sun, b.sun), moon: [...L(a.moon, b.moon), lerp(a.moon[2], b.moon[2], f)], planets };
  };
  const cloudAt = (tm) => {
    if (!D.hours.length) return null;
    const d = new Date(tm);
    const key = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}T${String(d.getHours()).padStart(2, "0")}:00`;
    const h = D.hours.find((x) => x[0] === key);
    return h ? { state: h[1], text: h[2], density: CLOUD_DENSITY[h[1]] ?? 0.5 } : null;
  };
  // 시간이 바뀔 때만 별 고도·방위를 다시 계산
  const starN = SKY.data.stars.length, faintN = faint.length;
  const sAlt = new Float32Array(starN), sAz = new Float32Array(starN);
  const fAlt = new Float32Array(faintN), fAz = new Float32Array(faintN);
  let computedFor = null, S = null;
  const compute = () => {
    if (computedFor === t) return;
    computedFor = t;
    const date = new Date(t);
    const st = SKY.data.stars;
    for (let i = 0; i < starN; i++) { const [alt, az] = altAz(st[i][0], st[i][1], opts.lat, opts.lon, date); sAlt[i] = alt; sAz[i] = az; }
    for (let i = 0; i < faintN; i++) { const [alt, az] = altAz(faint[i][0], faint[i][1], opts.lat, opts.lon, date); fAlt[i] = alt; fAz[i] = az; }
    const tk = trackAt(t);
    const [sunAlt, sunAz] = altAz(tk.sun[0], tk.sun[1], opts.lat, opts.lon, date);
    const [moonAlt, moonAz] = altAz(tk.moon[0], tk.moon[1], opts.lat, opts.lon, date);
    const planets = Object.entries(tk.planets).map(([k, p]) => { const [alt, az] = altAz(p[0], p[1], opts.lat, opts.lon, date); return { key: k, alt, az, mag: p[2] }; });
    S = { date, tk, sunAlt, sunAz, moonAlt, moonAz, illum: tk.moon[2], waxing: true, planets, cloud: cloudAt(t) };
    // 달이 차오르는 중인지 (30분 뒤 밝기와 비교)
    const later = trackAt(t + 1800e3);
    S.waxing = later.moon[2] >= tk.moon[2];
  };

  // 맨눈 한계 등급: 광공해 단계 기본값에서 달빛·박명만큼 밝아진 하늘을 뺀다
  const limitMag = () => {
    let lim = BORTLE_LIMIT[bortle] || 5.6;
    if (S.moonAlt > 0) lim -= 1.9 * S.illum * Math.sqrt(Math.sin(S.moonAlt));
    const sa = (S.sunAlt * 180) / Math.PI;
    const tw = sa >= 0 ? -1.5 : sa > -6 ? (-sa / 6) * 2 : sa > -12 ? 2 + ((-sa - 6) / 6) * 2 : sa > -18 ? 4 + ((-sa - 12) / 6) * (lim - 4) : 99;
    return Math.min(lim, tw);
  };

  // 화면 투영 (보는 방향 중심의 입체 사영)
  const view = () => {
    const y = rad(yaw), p = rad(pitch);
    const f = [Math.cos(p) * Math.sin(y), Math.cos(p) * Math.cos(y), Math.sin(p)];
    const r = [Math.cos(y), -Math.sin(y), 0];
    const u = [-Math.sin(p) * Math.sin(y), -Math.sin(p) * Math.cos(y), Math.cos(p)];
    const s = W / 2 / (2 * Math.tan(rad(fov) / 4));
    return (alt, az) => {
      const ca = Math.cos(alt), vx = ca * Math.sin(az), vy = ca * Math.cos(az), vz = Math.sin(alt);
      const Z = vx * f[0] + vy * f[1] + vz * f[2];
      if (Z < -0.35) return null;
      const X = vx * r[0] + vy * r[1], Y = vx * u[0] + vy * u[1] + vz * u[2], k = 2 / (1 + Z);
      return [W / 2 + X * k * s, H / 2 - Y * k * s];
    };
  };
  const pxPerDeg = () => W / fov;
  const horizon = (azDeg) => 1.2 + 1.6 * Math.sin(rad(azDeg * 3 + 20)) + 1.1 * Math.sin(rad(azDeg * 7 + 80)) + 0.6 * Math.sin(rad(azDeg * 17));   // 먼 산 능선(도)

  const render = () => {
    compute();
    // 사진 느낌: 장노출처럼 2.3등급 더 어두운 별까지 (맨눈 기준 숫자는 따로 표시)
    const P = view(), eyeLim = limitMag(), lim = photo ? Math.min(8.6, eyeLim + 2.3) : eyeLim, ppd = pxPerDeg();
    const sa = (S.sunAlt * 180) / Math.PI;
    const night = sa < -18 ? 1 : sa > -6 ? 0 : (-6 - sa) / 12;
    const moonLight = S.moonAlt > 0 ? S.illum * Math.sin(S.moonAlt) : 0;
    // 1) 하늘 바탕: 천정 색(어두움·달빛·박명) → 지평선 색(광공해 빛)
    const darkZ = mix([3, 5, 14], [16, 22, 40], (bortle - 1) / 8);
    const zen = mix(mix([38, 70, 128], darkZ, night), [24, 40, 82], moonLight * 0.6);
    const hor = mix(mix(mix([230, 140, 90], [46, 66, 120], Math.min(1, (-sa) / 12)), mix([18, 22, 40], [92, 70, 60], (bortle - 1) / 8), night), [40, 56, 96], moonLight * 0.5);
    const yH = (P(0, rad(yaw)) || [0, H])[1], yZ = (P(rad(70), rad(yaw)) || [0, -H])[1];
    const g = ctx.createLinearGradient(0, yH, 0, Math.min(yZ, yH - 1));
    g.addColorStop(0, rgb(hor)); g.addColorStop(0.35, rgb(mix(hor, zen, 0.7))); g.addColorStop(1, rgb(zen));
    ctx.fillStyle = g; ctx.fillRect(0, 0, W, H);
    // 해 쪽 박명 빛
    if (sa > -18) {
      const sp = P(0, S.sunAz);
      if (sp) {
        const rg = ctx.createRadialGradient(sp[0], sp[1], 0, sp[0], sp[1], 60 * ppd);
        rg.addColorStop(0, `rgba(255,170,110,${0.55 * (1 - night)})`); rg.addColorStop(1, "rgba(255,170,110,0)");
        ctx.fillStyle = rg; ctx.fillRect(0, 0, W, H);
      }
    }
    // 달 주변 하늘이 더 밝게
    if (S.moonAlt > 0) {
      const mp = P(S.moonAlt, S.moonAz);
      if (mp) {
        const rg = ctx.createRadialGradient(mp[0], mp[1], 0, mp[0], mp[1], 45 * ppd);
        rg.addColorStop(0, `rgba(170,190,240,${0.28 * S.illum})`); rg.addColorStop(1, "rgba(170,190,240,0)");
        ctx.fillStyle = rg; ctx.fillRect(0, 0, W, H);
      }
    }
    ctx.globalCompositeOperation = "lighter";
    // 2) 은하수 — 하늘이 충분히 어두울 때만(한계 등급 4.5 이상), 단계별로 겹쳐 칠해 안쪽이 짙게
    if (show.milky && lim > 4.4 && SKY.data.milky_way) {
      const a = Math.min(1, (lim - 4.4) / 2.2);
      ctx.filter = `blur(${Math.max(2, ppd * 0.8)}px)`;
      for (const lvl of SKY.data.milky_way) {
        ctx.beginPath();
        for (const ring of lvl.rings) {
          let started = false, ok = true;
          const pts = [];
          for (const [ra, dec] of ring) {
            const [alt, az] = altAz(ra, dec, opts.lat, opts.lon, S.date);
            const q = P(alt, az);
            if (!q) { ok = false; break; }
            pts.push(q);
          }
          if (!ok || pts.length < 3) continue;
          for (const q of pts) { if (!started) { ctx.moveTo(q[0], q[1]); started = true; } else ctx.lineTo(q[0], q[1]); }
          ctx.closePath();
        }
        ctx.fillStyle = `rgba(${photo ? "205,200,255" : "190,205,255"},${(photo ? 0.085 : 0.05) * a * (0.8 + lvl.level * 0.15)})`;
        ctx.fill("evenodd");
      }
      ctx.filter = "none";
    }
    // 3) 별: 지평선 쪽은 대기를 더 두껍게 지나 어두워진다(감쇠). 한계 등급보다 어두우면 그리지 않는다
    let visible = 0;
    const st = SKY.data.stars, zoom = Math.max(0.8, Math.min(1.8, 90 / fov));
    // 3-1) 한계 등급 바로 아래의 별들: 하나하나는 안 보여도 하늘을 오돌토돌하게 반짝이게 하는 알갱이 (6~8등급 + 6등급 목록의 희미한 별)
    if (lim > 4) {
      const dust = (alt, az, m0) => {
        if (alt < 0.03) return;
        const m = m0 + 0.28 * (Math.min(30, 1 / Math.sin(alt)) - 1);
        const d = m - lim;
        if (d > 2.4) return;
        const q = P(alt, az);
        if (!q || q[0] < 0 || q[0] > W || q[1] < 0 || q[1] > H) return;
        const a = d <= 0 ? 0.6 : 0.42 * Math.pow(10, -0.4 * d * 1.5);
        if (a < 0.02) return;
        ctx.globalAlpha = a;
        const s = d <= 0 ? 1.5 * zoom : 1.1;
        ctx.fillRect(q[0] - s / 2, q[1] - s / 2, s, s);
      };
      ctx.fillStyle = "#dfe6ff";
      for (let i = 0; i < faintN; i++) dust(fAlt[i], fAz[i], faint[i][2]);
      for (let i = 0; i < starN; i++) if (st[i][2] > lim - 0.3) dust(sAlt[i], sAz[i], st[i][2]);
    }
    for (let i = 0; i < starN; i++) {
      const alt = sAlt[i];
      if (alt < 0.005) continue;
      const air = Math.min(30, 1 / Math.sin(alt));
      const m = st[i][2] + 0.28 * (air - 1);
      if (m <= eyeLim) visible++;
      if (m > lim - 0.3) continue;
      const q = P(alt, sAz[i]);
      if (!q || q[0] < -5 || q[0] > W + 5 || q[1] < -5 || q[1] > H + 5) continue;
      // 한계 등급보다 얼마나 밝은가(등급 차)로 크기·밝기. 한계 근처 별은 작은 점, 1등성은 크고 번진다
      const over = lim - m;
      const r = Math.min(5, 0.9 + over * 0.55) * zoom;
      ctx.globalAlpha = Math.min(1, 0.55 + over * 0.18);
      ctx.fillStyle = starColor(st[i][3]);
      ctx.beginPath(); ctx.arc(q[0], q[1], r, 0, Math.PI * 2); ctx.fill();
      if (over > 2.5) {
        const R = r * (2.5 + Math.min(4, over - 2.5));
        const rg = ctx.createRadialGradient(q[0], q[1], 0, q[0], q[1], R);
        rg.addColorStop(0, rgb([220, 230, 255], Math.min(0.45, 0.1 * (over - 2)))); rg.addColorStop(1, "rgba(220,230,255,0)");
        ctx.globalAlpha = 1;
        ctx.fillStyle = rg; ctx.beginPath(); ctx.arc(q[0], q[1], R, 0, Math.PI * 2); ctx.fill();
      }
    }
    ctx.globalAlpha = 1;
    ctx.globalCompositeOperation = "source-over";
    // 4) 별자리 선·이름
    const focusKey = opts.focus?.key;
    if (show.lines || show.names) {
      ctx.lineWidth = 1;
      for (const [abbr, c] of Object.entries(SKY.data.constellations)) {
        const hot = abbr === focusKey;
        if ((show.lines && lim > 2) || hot) {      // 하늘이 밝아 별이 거의 안 보이면 선도 흐리게
          const la = Math.min(1, Math.max(0, (lim - 2) / 2.5));
          ctx.strokeStyle = hot ? "rgba(255,212,121,0.75)" : `rgba(140,180,255,${0.22 * la})`;
          ctx.lineWidth = hot ? 1.6 : 1;
          ctx.beginPath();
          for (const seg of c.lines) {
            let prev = null;
            for (const [ra, dec] of seg) {
              const [alt, az] = altAz(ra, dec, opts.lat, opts.lon, S.date);
              const q = alt > -0.05 ? P(alt, az) : null;
              if (q && prev) { ctx.moveTo(prev[0], prev[1]); ctx.lineTo(q[0], q[1]); }
              prev = q;
            }
          }
          ctx.stroke();
        }
        if (show.names && (c.rank === 1 || hot)) {
          const [alt, az] = altAz(c.center[0], c.center[1], opts.lat, opts.lon, S.date);
          const q = alt > rad(4) ? P(alt, az) : null;
          if (q) { ctx.font = `${hot ? 700 : 500} ${hot ? 14 : 12}px Pretendard Variable, sans-serif`; ctx.textAlign = "center";
            ctx.fillStyle = hot ? "rgba(255,220,140,0.95)" : "rgba(170,195,255,0.5)"; ctx.fillText(c.ko, q[0], q[1]); }
        }
      }
    }
    // 5) 성단·성운 (볼거리로 고른 것)
    if (focusKey && DSO_POS[focusKey]) {
      const [h, d] = DSO_POS[focusKey];
      const [alt, az] = altAz(h * 15, d, opts.lat, opts.lon, S.date);
      const q = alt > 0 ? P(alt, az) : null;
      if (q) { ctx.strokeStyle = "rgba(200,180,255,0.9)"; ctx.setLineDash([3, 3]); ctx.lineWidth = 1.5; ctx.beginPath(); ctx.arc(q[0], q[1], 14, 0, Math.PI * 2); ctx.stroke(); ctx.setLineDash([]);
        ctx.font = "700 13px Pretendard Variable, sans-serif"; ctx.textAlign = "left"; ctx.fillStyle = "#dccfff"; ctx.fillText(opts.focus.name, q[0] + 18, q[1] + 4); }
    }
    // 6) 행성·달
    for (const p of S.planets) {
      if (p.alt < 0.005) continue;
      const m = p.mag + 0.28 * (Math.min(30, 1 / Math.sin(p.alt)) - 1);
      if (m > lim + 0.5) continue;
      const q = P(p.alt, p.az);
      if (!q) continue;
      const r = Math.max(1.6, 3.6 - p.mag * 0.5) * zoom;
      const rg = ctx.createRadialGradient(q[0], q[1], 0, q[0], q[1], r * 5);
      rg.addColorStop(0, rgb([255, 236, 200], 0.45)); rg.addColorStop(1, "rgba(255,236,200,0)");
      ctx.fillStyle = rg; ctx.beginPath(); ctx.arc(q[0], q[1], r * 5, 0, Math.PI * 2); ctx.fill();
      ctx.fillStyle = PLANET_COLOR[p.key] || "#fff"; ctx.beginPath(); ctx.arc(q[0], q[1], r, 0, Math.PI * 2); ctx.fill();
      const hot = p.key === focusKey;
      if (hot) { ctx.strokeStyle = "rgba(255,212,121,0.95)"; ctx.lineWidth = 1.5; ctx.beginPath(); ctx.arc(q[0], q[1], r + 9, 0, Math.PI * 2); ctx.stroke(); }
      if (show.names || hot) { ctx.font = `${hot ? 700 : 600} 13px Pretendard Variable, sans-serif`; ctx.textAlign = "left"; ctx.fillStyle = hot ? "#ffe0a0" : "rgba(255,228,170,0.9)"; ctx.fillText(PLANET_KO[p.key], q[0] + r + 6, q[1] + 4); }
    }
    if (S.moonAlt > -0.01) {
      const q = P(S.moonAlt, S.moonAz);
      if (q) drawSimMoon(ctx, q[0], q[1], Math.max(9, 0.26 * ppd), S.illum, S.waxing, show.names);
    }
    // 7) 구름 (기상청 시간별 하늘 상태 → 덮는 정도). 바람에 천천히 흐른다
    const cl = S.cloud;
    if (show.clouds && cl && cl.density > 0.08) {
      const hr = new Date(t); hr.setMinutes(0, 0, 0);
      const rnd = mulberry(Math.floor(hr.getTime() / 3600e3));
      const drift = ((t - hr.getTime()) / 3600e3) * 10;
      const n = Math.round(30 + cl.density * 110);
      const lit = mix([38, 44, 62], [96, 104, 126], Math.min(1, moonLight * 1.4 + (bortle - 1) / 14 + (1 - night) * 0.5));
      for (let i = 0; i < n; i++) {
        const az = rad((rnd() * 360 + drift) % 360), alt = Math.asin(rnd() * 0.97);
        const size = (8 + rnd() * 22) * (0.6 + cl.density * 0.8);
        const q = P(alt, az);
        if (!q) continue;
        const R = size * ppd * (0.4 + 0.6 * Math.cos(alt));
        const rg = ctx.createRadialGradient(q[0], q[1], 0, q[0], q[1], R);
        const a = (0.35 + rnd() * 0.45) * Math.min(1, cl.density * 1.15);
        rg.addColorStop(0, rgb(lit, a)); rg.addColorStop(0.6, rgb(lit, a * 0.6)); rg.addColorStop(1, rgb(lit, 0));
        ctx.fillStyle = rg; ctx.beginPath(); ctx.ellipse(q[0], q[1], R * 1.4, R * 0.8, 0, 0, Math.PI * 2); ctx.fill();
      }
    }
    // 8) 땅과 먼 산 능선, 방위
    ctx.beginPath();
    let first = true;
    for (let a = yaw - fov; a <= yaw + fov; a += Math.max(0.5, fov / 160)) {
      const q = P(rad(horizon(a)), rad(a));
      if (!q) continue;
      if (first) { ctx.moveTo(q[0], q[1]); first = false; } else ctx.lineTo(q[0], q[1]);
    }
    ctx.lineTo(W + 50, H + 50); ctx.lineTo(-50, H + 50); ctx.closePath();
    const gg = ctx.createLinearGradient(0, yH - 20, 0, H);
    gg.addColorStop(0, rgb(mix([10, 14, 24], [40, 34, 34], (bortle - 1) / 10))); gg.addColorStop(1, "#020308");
    ctx.fillStyle = gg; ctx.fill();
    ctx.font = "700 13px IBM Plex Mono, monospace"; ctx.textAlign = "center";
    for (const [label, a] of DIRS8) {
      const q = P(rad(-3), rad(a));
      if (q && q[1] < H - 4) { ctx.fillStyle = label.length === 1 ? "#f6c96b" : "rgba(246,201,107,0.6)"; ctx.fillText(label, q[0], q[1] + 14); }
    }
    // 정보 줄
    const phase = sa >= 0 ? "낮" : sa > -6 ? "시민 박명" : sa > -12 ? "항해 박명" : sa > -18 ? "천문 박명" : "완전한 밤";
    const ma = Math.round((S.moonAlt * 180) / Math.PI);
    $info.innerHTML = `<span>${phase}</span><span>달 ${Math.round(S.illum * 100)}%${ma > 0 ? ` · 고도 ${ma}°` : " · 지평선 아래"}</span>
      <span>구름 ${cl ? esc(cl.text || cl.state) : "예보 없음"}</span>
      <span>맨눈 한계 <b>${eyeLim > 7.5 ? "-" : eyeLim.toFixed(1)}</b>등급 · 맨눈에 보이는 별 약 <b>${visible.toLocaleString()}</b>개</span>
      ${photo ? `<span class="photo-note">사진(장노출) 느낌 — 실제 맨눈보다 많이 보여요</span>` : ""}
      <span class="dim">하늘 밝기 ${esc(SIM_QUALITY.find(([b]) => b === bortle)?.[1] || "")}${opts.bortleNote ? ` (${esc(opts.bortleNote)})` : ""}</span>`;
    const d = new Date(t);
    $time.textContent = `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
  };

  const loop = (now) => {
    const dt = Math.min(0.1, (now - last) / 1000);
    last = now;
    if (playing) {
      t += dt * Number($speed.value) * 1000;
      if (t >= T1) { t = T1; playing = false; $play.textContent = "▶ 재생"; }
      $range.value = Math.round((t - T0) / 60000);
      dirty = true;
    }
    if (dirty) { render(); dirty = false; }
    raf = requestAnimationFrame(loop);
  };

  // 처음 볼 방향: 볼거리로 고른 천체 쪽, 없으면 남쪽
  const lookAtFocus = () => {
    compute();
    const f = opts.focus;
    let alt = null, az = null;
    if (f?.key && PLANET_KO[f.key]) { const p = S.planets.find((x) => x.key === f.key); if (p) [alt, az] = [p.alt, p.az]; }
    else if (f?.key === "moon") [alt, az] = [S.moonAlt, S.moonAz];
    else if (f?.ra != null) [alt, az] = altAz(f.ra, f.dec, opts.lat, opts.lon, S.date);
    else if (f?.key && DSO_POS[f.key]) [alt, az] = altAz(DSO_POS[f.key][0] * 15, DSO_POS[f.key][1], opts.lat, opts.lon, S.date);
    else if (f?.key && SKY.data.constellations[f.key]) { const c = SKY.data.constellations[f.key]; [alt, az] = altAz(c.center[0], c.center[1], opts.lat, opts.lon, S.date); }
    if (alt == null) return;
    // 지평선이 화면 아래쪽에 남도록 시선은 15~30° (60° 높이까지는 화면 위쪽에 들어온다)
    yaw = (az * 180) / Math.PI; pitch = Math.max(15, Math.min(30, (alt * 180) / Math.PI - 25));
    if (alt < 0) toast(`${esc(f.name)}은(는) 이 시각에 지평선 아래에 있어요. 시간을 움직여 보세요`, "warn");
    dirty = true;
  };
  lookAtFocus();

  // ---- 조작
  let drag = null;
  canvas.addEventListener("pointerdown", (e) => { drag = { x: e.clientX, y: e.clientY, yaw, pitch }; canvas.setPointerCapture(e.pointerId); });
  canvas.addEventListener("pointermove", (e) => {
    if (!drag) return;
    const k = fov / W;
    yaw = (drag.yaw - (e.clientX - drag.x) * k + 360) % 360;
    pitch = Math.max(-10, Math.min(89, drag.pitch + (e.clientY - drag.y) * k));
    dirty = true;
  });
  canvas.addEventListener("pointerup", () => { drag = null; });
  canvas.addEventListener("wheel", (e) => { e.preventDefault(); fov = Math.max(20, Math.min(150, fov * (1 + e.deltaY * 0.0012))); dirty = true; }, { passive: false });
  $range.oninput = () => { t = T0 + Number($range.value) * 60000; dirty = true; };
  $play.onclick = () => { playing = !playing; if (playing && t >= T1) t = T0; $play.textContent = playing ? "❚❚ 멈춤" : "▶ 재생"; };
  $q.onchange = () => { bortle = Number($q.value); opts.bortleNote = null; dirty = true; };
  wrap.querySelectorAll("[data-t]").forEach((c) => (c.onchange = () => { show[c.dataset.t] = c.checked; dirty = true; }));
  wrap.querySelector("#sim-focus")?.addEventListener("click", lookAtFocus);
  const seg = wrap.querySelectorAll(".seg [data-m]");
  const setMode = (m) => { photo = m === "photo"; seg.forEach((b) => b.classList.toggle("on", b.dataset.m === m)); dirty = true; };
  seg.forEach((b) => (b.onclick = () => setMode(b.dataset.m)));
  setMode(photo ? "photo" : "eye");
  const onKey = (e) => {
    if (["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement?.tagName) && e.target !== $range) return;
    if (e.key === "Escape" && !host) close();
    if (e.key === "ArrowRight" || e.key === "ArrowLeft") { t = Math.min(T1, Math.max(T0, t + (e.key === "ArrowRight" ? 15 : -15) * 60000)); $range.value = Math.round((t - T0) / 60000); dirty = true; }
  };
  const close = () => {
    cancelAnimationFrame(raf);
    window.removeEventListener("resize", resize);
    document.removeEventListener("keydown", onKey);
    if (!host) document.body.style.overflow = "";
    wrap.remove();
  };
  wrap.querySelector(".sim-x")?.addEventListener("click", close);
  window.addEventListener("resize", resize);
  document.addEventListener("keydown", onKey);
  raf = requestAnimationFrame(loop);
  return {
    destroy: close,
    // 밤하늘 페이지에서 고른 천체 쪽으로 시선 돌리기 / 시각 바꾸기
    focus(f) { opts.focus = f; lookAtFocus(); },
    setTime(iso) { t = Math.min(T1, Math.max(T0, new Date(iso).getTime())); $range.value = Math.round((t - T0) / 60000); dirty = true; },
  };
}

function drawSimMoon(ctx, x, y, r, illum, waxing, label) {
  const glow = ctx.createRadialGradient(x, y, r * 0.8, x, y, r * 7);
  glow.addColorStop(0, `rgba(255,248,225,${0.18 + illum * 0.3})`); glow.addColorStop(1, "rgba(255,248,225,0)");
  ctx.fillStyle = glow; ctx.beginPath(); ctx.arc(x, y, r * 7, 0, Math.PI * 2); ctx.fill();
  ctx.fillStyle = "rgba(70,80,110,0.6)"; ctx.beginPath(); ctx.arc(x, y, r, 0, Math.PI * 2); ctx.fill();
  ctx.save(); ctx.translate(x, y); if (!waxing) ctx.scale(-1, 1);
  ctx.beginPath(); ctx.arc(0, 0, r, -Math.PI / 2, Math.PI / 2, false);
  ctx.ellipse(0, 0, Math.abs(1 - 2 * illum) * r, r, 0, Math.PI / 2, -Math.PI / 2, illum < 0.5);
  ctx.closePath(); ctx.fillStyle = "#f6f1de"; ctx.fill(); ctx.restore();
  if (label) { ctx.font = "700 13px Pretendard Variable, sans-serif"; ctx.textAlign = "left"; ctx.fillStyle = "#fff4d6"; ctx.fillText(`달 ${Math.round(illum * 100)}%`, x + r + 8, y + 4); }
}
