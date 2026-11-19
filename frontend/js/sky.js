// 천체 그림: 사진(위키미디어 공용, docs/image_sources.md) · 별자리 선 그림 · 오늘 밤 하늘 지도
// 별자리 선·별 좌표는 d3-celestial (BSD-3-Clause) 에서 받아 frontend/data/sky_data.json 으로 줄여 둔 것.
const SKY = { data: null, images: {} };
SKY.ready = Promise.all([
  fetch("data/sky_data.json").then((r) => r.json()).then((d) => (SKY.data = d)).catch(() => null),
  fetch("data/sky_images.json").then((r) => r.json()).then((d) => (SKY.images = d)).catch(() => null),
]).then(() => { hydrateSky(document); observeSky(); });

// 예전에 저장한 계획처럼 key 가 없는 대상은 이름으로 찾는다
const NAME_KEY = [["금성", "venus"], ["목성", "jupiter"], ["토성", "saturn"], ["화성", "mars"], ["수성", "mercury"], ["천왕성", "uranus"],
  ["달", "moon"], ["플레이아데스", "m45"], ["안드로메다", "m31"], ["오리온 대성운", "m42"], ["페르세우스 이중", "double_cluster"],
  ["프레세페", "m44"], ["헤르쿨레스", "m13"], ["고리 성운", "m57"], ["아령", "m27"], ["석호", "m8"], ["보데", "m81"], ["은하수", "milkyway"],
  ["오리온자리", "Ori"], ["카시오페이아", "Cas"], ["북두칠성", "UMa"], ["백조", "Cyg"], ["전갈", "Sco"], ["사자", "Leo"], ["페가수스", "Peg"],
  ["쌍둥이", "Gem"], ["황소", "Tau"], ["거문고", "Lyr"], ["큰개", "CMa"], ["궁수", "Sgr"], ["목동", "Boo"], ["처녀", "Vir"], ["마차부", "Aur"], ["독수리", "Aql"]];
const skyKey = (t) => t.key || (NAME_KEY.find(([n]) => (t.name || "").startsWith(n)) || [])[1] || "";

// 하늘 지도에 표시할 성단·성운 위치 (J2000, 시·도)
const DSO_POS = { m45: [3.79, 24.12], m31: [0.712, 41.27], m42: [5.588, -5.39], double_cluster: [2.33, 57.13], m44: [8.67, 19.98],
  m13: [16.695, 36.46], m57: [18.893, 33.03], m27: [19.993, 22.72], m8: [18.06, -24.38], m81: [9.926, 69.07], milkyway: [17.76, -28.94] };

// 자리표시자 — 자료를 받은 뒤 hydrateSky 가 사진·그림으로 채운다 (목록은 문자열로 먼저 그리기 때문)
function skyThumb(t, cls = "") {
  const k = skyKey(t);
  return `<span class="sky-thumb ${cls} k-${esc(t.kind || "")}" data-key="${esc(k)}" data-kind="${esc(t.kind || "")}"`
    + (t.ra != null ? ` data-ra="${t.ra}" data-dec="${t.dec}"` : "") + ` aria-hidden="true"></span>`;
}

function hydrateSky(root) {
  if (!SKY.data && !Object.keys(SKY.images).length) return;
  root.querySelectorAll(".sky-thumb:not(.done)").forEach((el) => {
    el.classList.add("done");
    const key = el.dataset.key, img = SKY.images[key];
    if (img) {
      el.innerHTML = `<img src="${esc(img.file)}" alt="" loading="lazy">`;
      el.title = `사진: ${img.artist} · ${img.license}`;
      el.classList.add("photo");
    } else if (SKY.data && SKY.data.constellations[key]) {
      const hl = el.dataset.ra ? [Number(el.dataset.ra), Number(el.dataset.dec)] : null;
      // 작은 칸은 그림판을 작게 잡아 선·별이 상대적으로 굵게 보이게
      const big = el.classList.contains("big");
      el.innerHTML = constellationSVG(key, { highlight: hl, w: big ? 120 : 52, h: big ? 90 : 52 });
      el.classList.add("figure");
    } else {
      el.classList.add("glyph");
    }
  });
}
function observeSky() {
  new MutationObserver((muts) => {
    if (muts.some((m) => m.addedNodes.length)) hydrateSky(document);
  }).observe(document.body, { childList: true, subtree: true });
}

const rad = (d) => (d * Math.PI) / 180;
function starColor(bv) {
  return bv < 0 ? "#b4cdff" : bv < 0.4 ? "#e6edff" : bv < 0.8 ? "#fff6dc" : bv < 1.3 ? "#ffe0a8" : "#ffc08a";
}
function nearestStar(ra, dec) {
  let best = null, bd = 0.35;
  for (const s of SKY.data.stars) {
    const d = Math.abs(s[1] - dec) + Math.abs(((s[0] - ra + 540) % 360) - 180) * Math.cos(rad(dec));
    if (d < bd) { bd = d; best = s; }
  }
  return best;
}

// 별자리 선 그림: 별자리 중심에 접하는 평면으로 투영(하늘을 올려다본 방향: 동쪽이 왼쪽)
function constellationSVG(abbr, { w = 120, h = 90, highlight = null, label = false } = {}) {
  const c = SKY.data.constellations[abbr];
  if (!c) return "";
  const pts = c.lines.flat();
  let vx = 0, vy = 0, vz = 0;
  for (const [ra, dec] of pts) { vx += Math.cos(rad(dec)) * Math.cos(rad(ra)); vy += Math.cos(rad(dec)) * Math.sin(rad(ra)); vz += Math.sin(rad(dec)); }
  const ra0 = Math.atan2(vy, vx), dec0 = Math.atan2(vz, Math.hypot(vx, vy));
  const proj = ([ra, dec]) => {
    const a = rad(ra) - ra0, d = rad(dec);
    const cosc = Math.sin(dec0) * Math.sin(d) + Math.cos(dec0) * Math.cos(d) * Math.cos(a);
    return [-(Math.cos(d) * Math.sin(a)) / cosc, (Math.cos(dec0) * Math.sin(d) - Math.sin(dec0) * Math.cos(d) * Math.cos(a)) / cosc];
  };
  const P = pts.map(proj);
  const xs = P.map((p) => p[0]), ys = P.map((p) => p[1]);
  const minX = Math.min(...xs), maxX = Math.max(...xs), minY = Math.min(...ys), maxY = Math.max(...ys);
  const pad = w < 80 ? 6 : 10, sc = Math.min((w - pad * 2) / (maxX - minX || 1), (h - pad * 2) / (maxY - minY || 1));
  const ox = (w - (maxX - minX) * sc) / 2, oy = (h - (maxY - minY) * sc) / 2;
  const xy = (p) => { const [x, y] = proj(p); return [ox + (x - minX) * sc, h - (oy + (y - minY) * sc)]; };
  const lines = c.lines.map((seg) => `<polyline points="${seg.map((p) => xy(p).map((v) => v.toFixed(1)).join(",")).join(" ")}"/>`).join("");
  const seen = new Set();
  const stars = pts.filter(([ra, dec]) => { const k = `${ra},${dec}`; if (seen.has(k)) return false; seen.add(k); return true; }).map((p) => {
    const s = nearestStar(p[0], p[1]);
    const mag = s ? s[2] : 4, r = Math.max(w < 80 ? 0.9 : 1.1, (3.6 - mag * 0.55) * (w < 80 ? 0.7 : 1));
    const [x, y] = xy(p);
    const hl = highlight && Math.abs(p[0] - highlight[0]) < 0.6 && Math.abs(p[1] - highlight[1]) < 0.6;
    return `<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="${(hl ? r + 1.6 : r).toFixed(1)}" fill="${hl ? "#ffd479" : starColor(s ? s[3] : 0.6)}"${hl ? ' class="hl"' : ""}/>`;
  }).join("");
  return `<svg class="cfig" viewBox="0 0 ${w} ${h}" preserveAspectRatio="xMidYMid meet"><g class="cl">${lines}</g>${stars}${label ? `<text x="${w / 2}" y="${h - 4}" text-anchor="middle">${esc(c.ko)}</text>` : ""}</svg>`;
}

// ------------------------------------------------------------ 오늘 밤 하늘 지도 (천정이 가운데, 가장자리가 지평선)
function altAz(raDeg, decDeg, lat, lon, date) {
  const jd = date.getTime() / 86400000 + 2440587.5;
  const gmst = (280.46061837 + 360.98564736629 * (jd - 2451545.0)) % 360;
  const ha = rad(gmst + lon - raDeg), d = rad(decDeg), la = rad(lat);
  const alt = Math.asin(Math.sin(d) * Math.sin(la) + Math.cos(d) * Math.cos(la) * Math.cos(ha));
  const az = Math.atan2(-Math.sin(ha) * Math.cos(d), Math.sin(d) * Math.cos(la) - Math.cos(d) * Math.sin(la) * Math.cos(ha));
  return [alt, az];      // 라디안, 방위각은 북에서 동쪽으로
}

function skyChart(el, { lat, lon, start, end, bodies = [], targets = [] }) {
  if (!SKY.data) { SKY.ready.then(() => SKY.data && skyChart(el, { lat, lon, start, end, bodies, targets })); return; }
  const S = 520, R = 238, C = S / 2;
  const t0 = new Date(start).getTime(), t1 = new Date(end).getTime();
  const step = 15 * 60000, n = Math.max(1, Math.round((t1 - t0) / step));
  const now = Date.now();
  let idx = now > t0 && now < t1 ? Math.round((now - t0) / step) : Math.min(n, Math.round((3 * 3600e3) / step));
  const want = new Set(targets.map(skyKey));
  el.innerHTML = `<div class="chart-wrap"><svg class="skychart" viewBox="0 0 ${S} ${S}" role="img" aria-label="오늘 밤 하늘 지도"></svg></div>
    <div class="chart-ctl"><span class="mono" id="chart-time"></span><input type="range" min="0" max="${n}" value="${idx}" aria-label="시각">
      <span class="dim">${fmt.hm(start)}–${fmt.hm(end)}</span></div>`;
  const svg = el.querySelector("svg"), $t = el.querySelector("#chart-time"), $r = el.querySelector("input");
  const xy = (alt, az) => { const r = R * Math.tan((Math.PI / 2 - alt) / 2); return [C - r * Math.sin(az), C - r * Math.cos(az)]; };
  const draw = () => {
    const date = new Date(t0 + idx * step);
    const pad = (v) => String(v).padStart(2, "0");
    $t.textContent = `${pad(date.getHours())}:${pad(date.getMinutes())}`;
    const P = (ra, dec) => { const [alt, az] = altAz(ra, dec, lat, lon, date); return alt > -0.02 ? xy(alt, az) : null; };
    let lines = "", labels = "", stars = "", marks = "";
    for (const [abbr, c] of Object.entries(SKY.data.constellations)) {
      const hot = want.has(abbr);
      for (const seg of c.lines) {
        let path = "", open = false;
        for (const p of seg) {
          const q = P(p[0], p[1]);
          if (q) { path += `${open ? "L" : "M"}${q[0].toFixed(1)} ${q[1].toFixed(1)}`; open = true; } else open = false;
        }
        if (path) lines += `<path d="${path}" class="${hot ? "hot" : ""}"/>`;
      }
      const q = P(c.center[0], c.center[1]);
      if (q && (c.rank === 1 || hot)) labels += `<text x="${q[0].toFixed(1)}" y="${q[1].toFixed(1)}" class="cn${hot ? " hot" : ""}">${esc(c.ko.replace("자리", ""))}</text>`;
    }
    for (const s of SKY.data.stars) {
      if (s[2] > 4.6) continue;
      const q = P(s[0], s[1]);
      if (q) stars += `<circle cx="${q[0].toFixed(1)}" cy="${q[1].toFixed(1)}" r="${Math.max(0.6, 3.1 - s[2] * 0.55).toFixed(2)}" fill="${starColor(s[3])}"/>`;
    }
    for (const [k, [h, d]] of Object.entries(DSO_POS)) {
      if (!want.has(k)) continue;
      const q = P(h * 15, d);
      if (q) marks += `<g class="dso"><circle cx="${q[0]}" cy="${q[1]}" r="6"/><text x="${q[0] + 9}" y="${q[1] + 4}">${esc((targets.find((t) => skyKey(t) === k) || {}).name?.replace(/\s*\(.*\)/, "") || k)}</text></g>`;
    }
    for (const b of bodies) {
      if (b.key === "uranus" && !want.has("uranus")) continue;     // 맨눈으로 안 보이는 천왕성은 볼거리일 때만
      const q = P(b.ra, b.dec);
      if (!q) continue;
      const moon = b.key === "moon";
      marks += `<g class="body ${moon ? "moon" : ""}"><circle cx="${q[0]}" cy="${q[1]}" r="${moon ? 9 : Math.max(3.2, 5.4 - b.mag * 0.5)}"/>`
        + `<text x="${q[0] + (moon ? 13 : 8)}" y="${q[1] + 4}">${esc(b.name)}</text></g>`;
    }
    const dirs = [["북", 0], ["동", 90], ["남", 180], ["서", 270]].map(([t, a]) => {
      const [x, y] = xy(0, rad(a)); const dx = (x - C) * 0.06, dy = (y - C) * 0.06;
      return `<text x="${x + dx}" y="${y + dy + 4}" class="dir">${t}</text>`;
    }).join("");
    svg.innerHTML = `<defs><radialGradient id="skyg" cx="50%" cy="50%" r="50%"><stop offset="0" stop-color="#16245a"/><stop offset="1" stop-color="#0a1232"/></radialGradient>
        <clipPath id="skyc"><circle cx="${C}" cy="${C}" r="${R}"/></clipPath></defs>
      <circle cx="${C}" cy="${C}" r="${R}" fill="url(#skyg)" class="rim"/>
      <g clip-path="url(#skyc)"><circle cx="${C}" cy="${C}" r="${R * Math.tan(rad(30))}" class="ring"/><circle cx="${C}" cy="${C}" r="${R * Math.tan(rad(15))}" class="ring"/>
        <g class="clines">${lines}</g><g>${stars}</g><g class="cnames">${labels}</g>${marks}</g>${dirs}`;
  };
  $r.oninput = () => { idx = Number($r.value); draw(); };
  draw();
}
