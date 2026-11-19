// 배경 밤하늘: 색이 다른 별(푸른 별·노란 별·주황 별), 천천히 떠다니며 가까워지면 별자리처럼 이어지는 선,
// 가끔 떨어지는 유성, 오늘 실제 위상대로 그린 달.
(() => {
  const canvas = document.createElement("canvas");
  canvas.id = "sky";
  canvas.setAttribute("aria-hidden", "true");
  document.body.prepend(canvas);
  const ctx = canvas.getContext("2d");
  const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  const LINK_DIST = 150;          // 이 거리 안의 별끼리 선으로 잇는다
  // 별 색: 실제 별처럼 흰색이 가장 많고, 푸른 별·노란 별·주황 별이 섞인다 [색, 비율]
  const PALETTE = [["#ffffff", 34], ["#eef3ff", 14], ["#cfe0ff", 14], ["#a9c6ff", 10], ["#fff1cf", 12], ["#ffd88f", 10], ["#ffb878", 6]];
  const TOTAL = PALETTE.reduce((s, [, w]) => s + w, 0);
  const pickColor = () => { let r = Math.random() * TOTAL; for (const [c, w] of PALETTE) { if ((r -= w) < 0) return c; } return "#fff"; };

  let W = 0, H = 0, DPR = 1;
  let dust = [];                   // 반짝이기만 하는 작은 별 (아주 느린 표류)
  let nodes = [];                  // 떠다니며 별자리를 만드는 밝은 별
  let meteors = [];
  let nextMeteor = performance.now() + 2500;
  let running = true;
  let moon = null;

  const rand = (a, b) => a + Math.random() * (b - a);

  // 오늘 달 위상: 기준 삭(2000-01-06 18:14 UTC)에서 지난 일수를 삭망월로 나눈 나머지
  function moonPhase(date = new Date()) {
    const SYN = 29.530588853;
    const days = (date.getTime() - Date.UTC(2000, 0, 6, 18, 14)) / 86400000;
    const p = ((days / SYN) % 1 + 1) % 1;                 // 0 삭, 0.5 망
    return { p, illum: (1 - Math.cos(2 * Math.PI * p)) / 2, waxing: p < 0.5 };
  }

  function resize() {
    DPR = Math.min(window.devicePixelRatio || 1, 2);
    W = window.innerWidth;
    H = window.innerHeight;
    canvas.width = W * DPR;
    canvas.height = H * DPR;
    canvas.style.width = W + "px";
    canvas.style.height = H + "px";
    ctx.setTransform(DPR, 0, 0, DPR, 0, 0);
    const area = W * H;
    dust = Array.from({ length: Math.min(460, Math.round(area / 3400)) }, () => ({
      x: Math.random() * W, y: Math.random() * H,
      r: rand(0.25, 1.15), base: rand(0.3, 0.85),
      tw: rand(0.6, 2.2), ph: Math.random() * Math.PI * 2,
      vx: rand(-0.012, 0.012), vy: rand(0.004, 0.02),
      c: pickColor(),
    }));
    nodes = Array.from({ length: Math.min(90, Math.round(area / 18000)) }, () => ({
      x: Math.random() * W, y: Math.random() * H,
      vx: rand(-0.14, 0.14), vy: rand(-0.14, 0.14),
      r: rand(0.9, 2.2), tw: rand(0.8, 1.8), ph: Math.random() * Math.PI * 2,
      c: pickColor(),
    }));
    // 달은 하늘이 트인 홈 화면에만. 넓은 화면은 제목과 오른쪽 카드 사이, 좁은 화면은 오른쪽 위
    // (다른 화면은 패널이 하늘을 덮어 달이 패널 가장자리에 반쯤 잘려 보이므로 그리지 않는다)
    const r = W < 700 ? 16 : 24;
    moon = !document.querySelector("main.landing") ? null
      : W >= 1100 ? { x: W * 0.475, y: 128, r, ...moonPhase() } : { x: W - 54, y: 98, r, ...moonPhase() };
    if (moon) moon.craters = [[-0.35, -0.2, 0.18], [0.25, 0.3, 0.14], [0.1, -0.45, 0.1], [-0.15, 0.45, 0.09], [0.45, -0.05, 0.08]];
  }

  function spawnMeteor() {
    const fromLeft = Math.random() < 0.5;
    const angle = rand(0.35, 0.6);
    const speed = rand(9, 14);
    meteors.push({
      x: fromLeft ? rand(-50, W * 0.6) : rand(W * 0.4, W + 50), y: rand(-40, H * 0.35),
      vx: Math.cos(angle) * speed * (fromLeft ? 1 : -1),
      vy: Math.sin(angle) * speed + 2,
      life: 0, max: rand(55, 80), len: rand(140, 240),
    });
  }

  function drawStar(x, y, r, alpha, color, glow) {
    ctx.globalAlpha = alpha;
    if (glow) {
      const g = ctx.createRadialGradient(x, y, 0, x, y, r * 5);
      g.addColorStop(0, color);
      g.addColorStop(1, "rgba(255,255,255,0)");
      ctx.fillStyle = g;
      ctx.beginPath();
      ctx.arc(x, y, r * 5, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.fillStyle = color;
    ctx.beginPath();
    ctx.arc(x, y, r, 0, Math.PI * 2);
    ctx.fill();
  }

  // 밝은 부분 = 밝은 쪽 반원 + 명암 경계(타원). 그믐 쪽(waning)은 좌우를 뒤집어 그린다.
  function drawMoon() {
    if (!moon) return;
    const { x, y, r, illum, waxing } = moon;
    const fade = Math.max(0, 1 - window.scrollY / 380);     // 아래로 내리면 사라진다 (제목과 겹치지 않게)
    if (fade <= 0) return;
    ctx.save();
    ctx.globalAlpha = fade;
    const halo = ctx.createRadialGradient(x, y, r * 0.8, x, y, r * (3 + illum * 3));
    halo.addColorStop(0, `rgba(255,244,214,${0.10 + illum * 0.22})`);
    halo.addColorStop(1, "rgba(255,244,214,0)");
    ctx.fillStyle = halo;
    ctx.beginPath(); ctx.arc(x, y, r * 6, 0, Math.PI * 2); ctx.fill();
    // 어두운 부분 (지구조)
    ctx.fillStyle = "rgba(60,72,110,0.55)";
    ctx.beginPath(); ctx.arc(x, y, r, 0, Math.PI * 2); ctx.fill();
    // 밝은 부분
    ctx.translate(x, y);
    if (!waxing) ctx.scale(-1, 1);
    const rx = Math.abs(1 - 2 * illum) * r;
    ctx.beginPath();
    ctx.arc(0, 0, r, -Math.PI / 2, Math.PI / 2, false);           // 오른쪽 반원 (위 → 아래)
    ctx.ellipse(0, 0, rx, r, 0, Math.PI / 2, -Math.PI / 2, illum < 0.5);   // 경계: 초승달이면 오른쪽, 차오르면 왼쪽으로
    ctx.closePath();
    const lit = ctx.createRadialGradient(-r * 0.3, -r * 0.3, r * 0.1, 0, 0, r);
    lit.addColorStop(0, "#fffbea");
    lit.addColorStop(1, "#e8e1c8");
    ctx.fillStyle = lit;
    ctx.fill();
    ctx.save();
    ctx.clip();
    ctx.fillStyle = "rgba(160,150,120,0.28)";
    for (const [cx, cy, cr] of moon.craters) { ctx.beginPath(); ctx.arc(cx * r, cy * r, cr * r, 0, Math.PI * 2); ctx.fill(); }
    ctx.restore();
    ctx.restore();
  }

  function frame(now) {
    if (!running) return;
    const t = now / 1000;
    ctx.clearRect(0, 0, W, H);

    // 1) 반짝이는 작은 별
    for (const s of dust) {
      if (!reduced) {
        s.x += s.vx; s.y += s.vy;
        if (s.y > H + 2) { s.y = -2; s.x = Math.random() * W; }
        if (s.x < -2) s.x = W + 2; else if (s.x > W + 2) s.x = -2;
      }
      const a = s.base * (0.55 + 0.45 * Math.sin(t * s.tw + s.ph));
      drawStar(s.x, s.y, s.r, a, s.c, false);
    }

    drawMoon();

    // 2) 떠다니는 별
    if (!reduced) {
      for (const n of nodes) {
        n.x += n.vx; n.y += n.vy;
        if (n.x < -20) n.x = W + 20; else if (n.x > W + 20) n.x = -20;
        if (n.y < -20) n.y = H + 20; else if (n.y > H + 20) n.y = -20;
      }
    }

    // 3) 별자리 선
    ctx.lineWidth = 0.8;
    ctx.strokeStyle = "#dce7ff";
    for (let i = 0; i < nodes.length; i++) {
      const a = nodes[i];
      for (let j = i + 1; j < nodes.length; j++) {
        const b = nodes[j];
        const dx = a.x - b.x, dy = a.y - b.y;
        if (Math.abs(dx) > LINK_DIST || Math.abs(dy) > LINK_DIST) continue;
        const d = Math.hypot(dx, dy);
        if (d < LINK_DIST) {
          ctx.globalAlpha = (1 - d / LINK_DIST) * 0.22;
          ctx.beginPath(); ctx.moveTo(a.x, a.y); ctx.lineTo(b.x, b.y); ctx.stroke();
        }
      }
    }
    for (const n of nodes) {
      const a = 0.72 + 0.28 * Math.sin(t * n.tw + n.ph);
      drawStar(n.x, n.y, n.r, a, n.c, true);
    }

    // 4) 유성
    if (!reduced && now > nextMeteor) {
      spawnMeteor();
      nextMeteor = now + rand(5000, 12000);
    }
    for (const m of meteors) {
      m.x += m.vx; m.y += m.vy; m.life++;
      const fade = m.life < 10 ? m.life / 10 : Math.max(0, 1 - (m.life - 10) / (m.max - 10));
      const sp = Math.hypot(m.vx, m.vy);
      const tx = m.x - (m.vx / sp) * m.len, ty = m.y - (m.vy / sp) * m.len;
      const g = ctx.createLinearGradient(m.x, m.y, tx, ty);
      g.addColorStop(0, "rgba(255,255,255,0.95)");
      g.addColorStop(0.25, "rgba(196,215,255,0.5)");
      g.addColorStop(1, "rgba(196,215,255,0)");
      ctx.globalAlpha = fade;
      ctx.strokeStyle = g;
      ctx.lineWidth = 1.6;
      ctx.beginPath(); ctx.moveTo(m.x, m.y); ctx.lineTo(tx, ty); ctx.stroke();
      drawStar(m.x, m.y, 1.4, fade, "#ffffff", true);
      ctx.strokeStyle = "#dce7ff";
    }
    meteors = meteors.filter((m) => m.life < m.max);

    ctx.globalAlpha = 1;
    if (!reduced) requestAnimationFrame(frame);
  }

  window.addEventListener("resize", () => { resize(); if (reduced) frame(performance.now()); });
  document.addEventListener("visibilitychange", () => {
    // 탭이 보이지 않으면 멈춰서 배터리·CPU 를 아낀다
    running = !document.hidden;
    if (running && !reduced) requestAnimationFrame(frame);
  });

  resize();
  requestAnimationFrame(frame);
})();
