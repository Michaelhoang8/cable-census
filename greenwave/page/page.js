const $ = (id) => document.getElementById(id),
  whole = (x) => Math.round(x).toLocaleString("en-CA"),
  HOW = { loose: "Whenever", same: "All at once", wave: "Green wave" },
  PER = { am: "Morning", pm: "Afternoon" };
let street = D.corridors[0],
  period = "pm",
  how = "loose",
  mine = null,
  picked = -1,
  run,
  clock = 0;
const key = () => `${street.id}-${period}`,
  plan = () => D.plans[key()],
  starts = () => mine ?? plan()[how].starts,
  now = () => ({ cycle: plan().cycle, greens: plan().greens, starts: starts() });

const cv = $("cv"),
  g = cv.getContext("2d");
let W, H, X, Y, SPAN;
const TOP = 176,
  FROM = 900;
function size() {
  W = Math.max($("road").clientWidth, 1000);
  H = 860;
  const d = Math.min(2, devicePixelRatio || 1);
  cv.width = W * d;
  cv.height = H * d;
  cv.style.width = `${W}px`;
  cv.style.height = `${H}px`;
  g.setTransform(d, 0, 0, d, 0, 0);
  const far = street.signals.at(-1).at;
  X = (m) => 46 + (m / far) * (W - 146);
  SPAN = 330;
  Y = (t) => TOP + ((t - FROM) / SPAN) * (H - TOP);
}
function paths() {
  run = drive(street.signals, period, now(), { seed: 3, minutes: SPAN / 60 + 0.2, warm: FROM / 60, keep: { from: FROM, to: FROM + SPAN } }).paths;
}
function draw() {
  const { cycle, greens, starts: s } = now(),
    S = street.signals;
  g.clearRect(0, 0, W, H);
  // paths first, so that the lights stay readable on top of them
  g.save();
  g.beginPath();
  g.rect(0, TOP, W, H - TOP);
  g.clip();
  g.lineJoin = "round";
  for (const { dir, path } of run) {
    g.strokeStyle = dir > 0 ? "#1d5fd0" : "#141414";
    g.lineWidth = 0.9;
    g.globalAlpha = 0.62;
    g.beginPath();
    path.forEach(([t, x], i) => (i ? g.lineTo(X(x), Y(t)) : g.moveTo(X(x), Y(t))));
    g.stroke();
  }
  g.globalAlpha = 1;
  g.strokeStyle = "#e5342b";
  g.lineWidth = 1.7;
  g.beginPath();
  for (const { path } of run)
    for (let i = 1; i < path.length; i++)
      if (path[i][2] < 1.5) {
        g.moveTo(X(path[i - 1][1]), Y(path[i - 1][0]));
        g.lineTo(X(path[i][1]), Y(path[i][0]));
      }
  g.stroke();
  S.forEach((q, i) => {
    const x = X(q.at),
      on = greens[i].main + RULES.bonus;
    g.fillStyle = "#ffffff";
    g.fillRect(x - 6, TOP, 12, H - TOP);
    g.fillStyle = "#e5342b";
    g.fillRect(x - 4.5, TOP, 9, H - TOP);
    g.fillStyle = "#009b5a";
    const first = FROM - ((((FROM - s[i]) % cycle) + cycle) % cycle);
    for (let t = first; t < FROM + SPAN; t += cycle) g.fillRect(x - 4.5, Y(t), 9, Y(t + on) - Y(t));
    if (i === picked) {
      g.strokeStyle = "#141414";
      g.lineWidth = 3;
      g.strokeRect(x - 8, TOP + 2, 16, H - TOP - 4);
    }
  });
  g.restore();
  // the street itself, from above, at this moment
  const t = FROM + clock,
    mid = 128;
  g.fillStyle = "#e9ecef";
  g.fillRect(0, mid - 17, W, 34);
  g.strokeStyle = "#fff";
  g.lineWidth = 2;
  g.setLineDash([14, 12]);
  g.beginPath();
  g.moveTo(0, mid);
  g.lineTo(W, mid);
  g.stroke();
  g.setLineDash([]);
  for (const { dir, path } of run) {
    if (t < path[0][0] || t > path.at(-1)[0]) continue;
    const i = Math.min(path.length - 2, Math.floor((t - path[0][0]) / 0.5)),
      f = (t - path[i][0]) / 0.5,
      x = path[i][1] + (path[i + 1][1] - path[i][1]) * f;
    g.fillStyle = path[i][2] < 1.5 ? "#e5342b" : dir > 0 ? "#1d5fd0" : "#141414";
    g.beginPath();
    g.arc(X(x), mid + (dir > 0 ? 8 : -8), 3.1, 0, 7);
    g.fill();
  }
  g.textBaseline = "middle";
  let taken = -99;
  S.forEach((q, i) => {
    const x = X(q.at),
      p = (((t - s[i]) % cycle) + cycle) % cycle,
      on = p < greens[i].main + RULES.bonus;
    g.fillStyle = on ? "#009b5a" : "#e5342b";
    g.beginPath();
    g.arc(x, mid, 10, 0, 7);
    g.fill();
    g.strokeStyle = "#fff";
    g.lineWidth = 2.5;
    g.stroke();
    g.fillStyle = "#141414";
    g.save();
    if (x - taken < 27) return g.restore();
    taken = x;
    g.translate(x, 100);
    g.rotate(-0.62);
    g.font = `${i === picked ? 680 : 480} 16px Jost,sans-serif`;
    g.fillText(q.cross.split(" / ")[0], 0, 0);
    g.restore();
  });
  g.strokeStyle = "#141414";
  g.lineWidth = 1.5;
  g.beginPath();
  g.moveTo(0, Y(t));
  g.lineTo(W, Y(t));
  g.stroke();
}
function numbers() {
  const P = plan(),
    r = mine ? drive(street.signals, period, now(), { seed: 1 }) : P[how],
    base = P.loose;
  $("nums").innerHTML =
    "<div><b></b><span>lost at each light</span></div><div><b></b><span>stops per 100 lights</span></div><div><b></b><span>end to end</span></div><p></p>";
  const b = $("nums").querySelectorAll("b"),
    less = 1 - r.hours / base.hours;
  b[0].textContent = `${r.wait.toFixed(1)} s`;
  b[1].textContent = whole(r.stops * 100);
  b[2].textContent = `${Math.floor(r.trip / 60)}:${String(Math.round(r.trip % 60)).padStart(2, "0")}`;
  $("nums").lastChild.textContent = mine
    ? `Your version: ${Math.abs(less) < 0.01 ? "the same waiting as" : `${whole(Math.abs(less) * 100)}% ${less > 0 ? "less" : "more"} waiting than`} lights that start whenever.`
    : how === "loose"
      ? "Every light runs on its own. Drag any light's bar up or down to start its green at another moment."
      : `${whole(Math.abs(less) * 100)}% ${less > 0 ? "less" : "more"} waiting than lights that start whenever, with the same greens. Drag a bar to try to beat it.`;
  $("reset").style.visibility = mine ? "visible" : "hidden";
}
function words() {
  $("lead").textContent =
    `${{ 10: "Ten", 12: "Twelve", 14: "Fourteen" }[street.signals.length]} lights, one street, and no extra green for anyone. Move the moment each green starts, and about a third of the waiting disappears.`;
  const P = plan(),
    cut = (k) => Math.round((1 - D.plans[k].wave.hours / D.plans[k].loose.hours) * 100),
    keys = Object.keys(D.plans),
    all = keys.map(cut);
  $("h").textContent = `${Math.min(...all)} to ${Math.max(...all)}% less waiting`;
  $("p1").textContent = "Each light still gives every street the same seconds of green, so side streets wait no longer. Only the starting moments change.";
  $("p2").textContent =
    "The planner works with flowing traffic. The numbers come from a second, separate program that drives cars one by one: each follows the car ahead, each has its own speed, and they arrive at random.";
  $("all").innerHTML =
    "<thead><tr><th>Hours lost by all drivers, per hour</th><th>Whenever</th><th>All at once</th><th>Green wave</th></tr></thead><tbody></tbody>";
  for (const k of keys) {
    const [id, per] = k.split("-"),
      r = $("all").tBodies[0].insertRow(),
      Q = D.plans[k];
    r.insertCell().textContent = `${D.corridors.find((c) => c.id === id).name}, ${PER[per].toLowerCase()}`;
    r.insertCell().textContent = whole(Q.loose.hours);
    r.insertCell().textContent = whole(Q.same.hours);
    r.insertCell().innerHTML = `<b>${whole(Q.wave.hours)}</b>`;
  }
  $("sheet").innerHTML =
    `<thead><tr><th>Light, west to east</th><th>Counted</th><th>Cars an hour<br>on the main street</th><th>Main green</th><th>Side green</th><th>Main green starts</th></tr></thead><tbody></tbody>`;
  street.signals.forEach((q, i) => {
    const r = $("sheet").tBodies[0].insertRow(),
      n = (leg) => ["l", "t", "r"].reduce((a, m) => a + q[period][leg + m][0], 0);
    [q.cross, q.counted, whole(n("w") + n("e")), `${P.greens[i].main} s`, `${P.greens[i].side} s`, `${starts()[i]} s into the ${P.cycle} s cycle`].forEach(
      (v) => (r.insertCell().textContent = v),
    );
  });
}
function choose(id, options, get, set) {
  for (const [k, label] of Object.entries(options)) {
    const b = document.createElement("button");
    b.textContent = label;
    b.onclick = () => {
      set(k);
      mine = null;
      all();
    };
    b.dataset.k = k;
    $(id).append(b);
  }
  choose.each.push(() => [...$(id).children].forEach((b) => b.setAttribute("aria-pressed", String(!(id === "how" && mine) && b.dataset.k === get()))));
}
choose.each = [];
function all() {
  size();
  paths();
  draw();
  numbers();
  words();
  choose.each.forEach((f) => f());
}
function shift(i, seconds) {
  const c = plan().cycle;
  mine = starts().map((v, j) => (j === i ? (((v + seconds) % c) + c) % c : v));
  paths();
  draw();
}
choose(
  "street",
  Object.fromEntries(D.corridors.map((c) => [c.id, c.name.replace(" Avenue East", " Ave East")])),
  () => street.id,
  (k) => ((street = D.corridors.find((c) => c.id === k)), (picked = -1)),
);
choose(
  "period",
  PER,
  () => period,
  (k) => (period = k),
);
choose(
  "how",
  HOW,
  () => how,
  (k) => (how = k),
);
$("reset").onclick = () => ((mine = null), all());
const near = (x) => street.signals.reduce((b, q, i) => (Math.abs(X(q.at) - x) < Math.abs(X(street.signals[b].at) - x) ? i : b), 0);
cv.addEventListener("pointerdown", (e) => {
  const i = near(e.offsetX);
  if (Math.abs(X(street.signals[i].at) - e.offsetX) > 16) return;
  e.preventDefault();
  cv.setPointerCapture(e.pointerId);
  picked = i;
  let last = e.offsetY;
  const move = (m) => {
      const s = Math.round(((m.offsetY - last) / (H - TOP)) * SPAN);
      if (!s) return;
      last = m.offsetY;
      shift(i, s);
    },
    up = () => {
      cv.removeEventListener("pointermove", move);
      cv.removeEventListener("pointerup", up);
      cv.removeEventListener("pointercancel", up);
      numbers();
      words();
      choose.each.forEach((f) => f());
      draw();
    };
  cv.addEventListener("pointermove", move);
  cv.addEventListener("pointerup", up);
  cv.addEventListener("pointercancel", up);
});
cv.addEventListener("pointermove", (e) => (cv.style.cursor = Math.abs(X(street.signals[near(e.offsetX)].at) - e.offsetX) < 16 ? "ns-resize" : "default"));
cv.addEventListener("keydown", (e) => {
  const n = street.signals.length;
  if (e.key === "ArrowRight" || e.key === "ArrowLeft") picked = (picked + (e.key === "ArrowRight" ? 1 : n - 1 + (picked < 0 ? 1 : 0))) % n;
  else if ((e.key === "ArrowUp" || e.key === "ArrowDown") && picked >= 0) {
    shift(picked, e.key === "ArrowUp" ? -2 : 2);
    numbers();
    words();
  } else return;
  e.preventDefault();
  draw();
});
addEventListener("resize", () => {
  size();
  draw();
});
document.fonts
  .load("500 16px Jost")
  .catch(() => {})
  .then(() => {
    all();
    if (matchMedia("(prefers-reduced-motion:reduce)").matches) return;
    let before = performance.now();
    const tick = (t) => {
      if (!document.hidden && scrollY < cv.getBoundingClientRect().bottom + scrollY) {
        clock = (clock + Math.min(0.1, (t - before) / 1000) * 12) % SPAN;
        draw();
      }
      before = t;
      requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
  });
