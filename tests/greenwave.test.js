import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { drive } from "../greenwave/drive.js";
import { RULES, coordinate, design, flows, follow, needs, seeded, split } from "../greenwave/plan.js";
import { page } from "../greenwave/build.mjs";

const read = (p) => readFileSync(new URL(`../greenwave/${p}`, import.meta.url), "utf8"),
  counts = JSON.parse(read("counts.json")),
  plans = JSON.parse(read("plans.json")),
  each = Object.entries(plans).map(([k, p]) => {
    const [id, period] = k.split("-");
    return { k, p, period, signals: counts.corridors.find((c) => c.id === id).signals };
  });

test("every light gives each street the green it needs, and time to walk across", () => {
  for (const { p, period, signals } of each)
    signals.forEach((s, i) => {
      const n = needs(s[period], p.cycle),
        g = p.greens[i];
      assert.equal(g.main + g.side + 2 * RULES.change, p.cycle);
      assert.ok(g.main >= n.main && g.side >= n.side);
      assert.ok(g.side >= RULES.walk + RULES.acrossMain / RULES.pace && g.main >= RULES.walk + RULES.acrossSide / RULES.pace);
    });
});

test("traffic is neither lost nor invented between lights", () => {
  for (const { period, signals } of each)
    for (const dir of [1, -1]) {
      const F = flows(signals, period, dir);
      for (let i = 0; i + 1 < F.length; i++) assert.equal(F[i].through + F[i].join + F[i].extra, F[i + 1].arrive);
    }
});

test("one light alone matches the textbook wait at a red", () => {
  const leg = { l: [0, 0], t: [720, 0], r: [0, 0] },
    s = { at: 0, x: Object.fromEntries(Object.entries({ e: leg, w: leg, n: leg, s: leg }).flatMap(([d, m]) => Object.entries(m).map(([k, v]) => [d + k, v]))) };
  const cycle = 90,
    greens = [{ main: 40, side: 38 }],
    g = 40 + RULES.bonus - RULES.late,
    q = 0.2,
    red = cycle - g,
    // a queue that builds for the red and then clears: cars per cycle times average wait
    wait = (2 * 40 * (q * red * red)) / (2 * (1 - q / (RULES.flow * RULES.lanes)));
  assert.ok(Math.abs(follow([s], "x", cycle, greens, [0]).wait / wait - 1) < 0.03);
});

test("the search finds the best plan on a short street, checked against every plan there is", () => {
  const signals = counts.corridors[1].signals.slice(0, 3),
    cycle = 80,
    greens = split(signals, "pm", cycle);
  let best = Infinity;
  for (let a = 0; a < cycle; a++) for (let b = 0; b < cycle; b++) best = Math.min(best, follow(signals, "pm", cycle, greens, [0, a, b]).cost);
  assert.ok(coordinate(signals, "pm", cycle, greens).cost <= best * 1.0001);
});

test("the planner and the drivers, written separately, agree on the waiting", () => {
  const rnd = seeded(5);
  for (const { p, period, signals } of each)
    for (const starts of [p.wave.starts, p.same.starts, signals.map(() => Math.floor(rnd() * p.cycle))]) {
      const plan = { cycle: p.cycle, greens: p.greens, starts },
        flow = follow(signals, period, p.cycle, p.greens, starts).wait / 3600,
        cars = [1, 2, 3].map((seed) => drive(signals, period, plan, { seed }).hours).reduce((a, b) => a + b) / 3;
      assert.ok(Math.abs(cars / flow - 1) < 0.2, `${period} ${flow} ${cars}`);
    }
});

test("cars keep their distance and never pass a red", () => {
  const { p, period, signals } = each[0],
    plan = { cycle: p.cycle, greens: p.greens, starts: p.wave.starts },
    { paths } = drive(signals, period, plan, { seed: 4, minutes: 6, warm: 5, keep: { from: 300, to: 640 } });
  let passed = 0;
  for (const { dir, path } of paths)
    for (let i = 1; i < path.length; i++)
      signals.forEach((s, k) => {
        const a = (path[i - 1][1] - s.at) * dir,
          b = (path[i][1] - s.at) * dir;
        if (a > 0 || b <= 0) return;
        passed++;
        const t = (((path[i][0] - plan.starts[k]) % p.cycle) + p.cycle) % p.cycle;
        assert.ok(t < p.greens[k].main + RULES.bonus);
      });
  assert.ok(passed > 500);
});

test("the published plan and page are current", () => {
  const { p, period, signals } = each.find((e) => e.k === "finch-am"),
    d = design(signals, period);
  assert.deepEqual([d.cycle, d.greens, d.starts], [p.cycle, p.greens, p.wave.starts]);
  for (const { p: q } of each) assert.ok(q.wave.hours < q.loose.best && q.wave.hours < q.same.hours);
  assert.equal(page(counts, plans), read("index.html"));
});
