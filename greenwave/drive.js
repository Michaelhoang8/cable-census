// A street of individual drivers, written separately from the planner so it can check the planner's work.
// Each car keeps a safe gap behind the one ahead (Newell's rule) and stops at red. Nothing here is averaged.
import { RULES, flows, seeded } from "./plan.js";

const STEP = 0.5,
  LAG = 3, // steps a driver runs behind the car ahead
  GAP = 7; // metres from one bumper to the next in a queue

/** Drive the street for `minutes`. Returns what drivers met, and with `keep` every car's path for drawing. */
export function drive(signals, period, plan, { seed = 1, minutes = 60, warm = 15, keep = null } = {}) {
  const R = RULES,
    rnd = seeded(seed * 7919 + 13),
    { cycle, greens, starts } = plan,
    steps = Math.round(((warm + minutes) * 60) / STEP),
    totals = { wait: 0, stops: 0, passes: 0, trips: [], free: 0 },
    paths = [];
  const phase = (k, t) => (((t - starts[k]) % cycle) + cycle) % cycle;
  for (const dir of [1, -1]) {
    const F = flows(signals, period, dir),
      n = signals.length,
      far = signals[n - 1].at,
      at = (k) => (dir > 0 ? signals[k].at : far - signals[k].at),
      idx = (i) => (dir > 0 ? i : n - 1 - i),
      line = F.map((_, i) => at(idx(i)) + 200),
      end = line[n - 1] + 150,
      lanes = Array.from({ length: R.lanes }, () => []),
      due = [];
    // everyone who will turn up, and where
    const turnUp = (rate, x, k) => {
      for (let t = 0; ; ) {
        t += (-Math.log(1 - rnd()) * 3600) / rate;
        if (!(t < steps * STEP)) return;
        let when = t;
        if (k !== undefined) {
          // side traffic can only join on its own green
          const open = greens[k].main + R.change,
            p = phase(k, t);
          when = p < open ? t + open - p + rnd() * greens[k].side : p > open + greens[k].side ? t + cycle - p + open + rnd() * greens[k].side : t;
        }
        due.push({ when, x });
      }
    };
    turnUp(F[0].arrive, 0);
    F.forEach((f, i) => {
      if (i + 1 === n) return;
      if (f.join) turnUp(f.join, line[i] + GAP + 1, idx(i));
      if (f.extra > 0) turnUp(f.extra, line[i] + f.gap * 0.4);
    });
    due.sort((a, b) => a.when - b.when);
    const waiting = new Map();
    let next = 0;
    for (let s = 0; s < steps; s++) {
      const t = s * STEP,
        count = t >= warm * 60;
      while (next < due.length && due[next].when <= t) {
        const d = due[next++];
        if (!waiting.has(d.x)) waiting.set(d.x, 0);
        waiting.set(d.x, waiting.get(d.x) + 1);
      }
      for (const [x, many] of waiting)
        for (let m = many; m > 0; m--) {
          // take the lane with the most room, if there is any
          let pick = null;
          lanes.forEach((lane, l) => {
            let j = lane.findIndex((c) => c.x < x);
            if (j < 0) j = lane.length;
            const ahead = j ? lane[j - 1].x - x : 1e9,
              behind = j < lane.length ? x - lane[j].x : 1e9;
            const room = Math.min(ahead, behind);
            if (ahead > (x ? GAP : 14) && behind > GAP * 0.99 && (!pick || room > pick.room)) pick = { l, j, room };
          });
          if (!pick) break;
          waiting.set(x, waiting.get(x) - 1);
          // drivers differ by a few kilometres an hour, which is what spreads a platoon out
          const v = R.speed * (1 + 0.06 * (rnd() + rnd() + rnd() - 1.5)),
            here = line.findIndex((q) => q > x);
          const c = { x, v, born: t, from: x, old: Array(LAG + 1).fill(x), next: here, off: false, slow: false, path: keep ? [] : null, whole: x === 0 };
          lanes[pick.l].splice(pick.j, 0, c);
          if (keep) paths.push({ dir, c });
        }
      for (const lane of lanes) {
        for (let j = 0; j < lane.length; j++) {
          const c = lane[j],
            lead = j ? lane[j - 1] : null;
          let to = c.x + c.v * STEP;
          if (lead) to = Math.min(to, lead.old[LAG - 1] - GAP);
          const i = c.next;
          if (i < n && to >= line[i]) {
            const p = phase(idx(i), t);
            if (p >= greens[idx(i)].main + R.bonus) to = Math.min(to, line[i]);
          }
          to = Math.max(to, c.x);
          const speed = (to - c.x) / STEP;
          if (count) totals.wait += STEP * Math.max(0, 1 - speed / c.v);
          if (speed < 1.5 && !c.slow) {
            c.slow = true;
            if (count) totals.stops++;
          } else if (speed > 6) c.slow = false;
          if (i < n && to > line[i]) {
            c.next++;
            if (count) totals.passes++;
            const f = F[i],
              stay = f.through / Math.max(f.arrive, 1),
              out = f.extra < 0 ? 1 + f.extra / (f.through + f.join) : 1;
            if (rnd() > (i + 1 < n ? stay * out : 1)) c.off = true;
          }
          c.x = to;
          if (c.path && t >= keep.from && t <= keep.to) c.path.push([t, dir > 0 ? to - 200 : far - (to - 200), speed]);
        }
        for (let j = lane.length - 1; j >= 0; j--) {
          const c = lane[j];
          c.old.pop();
          c.old.unshift(c.x);
          if (c.off || c.x > end) {
            if (!c.off && c.whole && c.born >= warm * 60) {
              totals.trips.push(t - c.born);
              totals.free += (end - c.from) / c.v;
            }
            lane.splice(j, 1);
          }
        }
      }
    }
  }
  const trips = totals.trips.length;
  return {
    wait: totals.wait / totals.passes, // seconds lost at each light
    stops: totals.stops / totals.passes, // share of lights a driver stops at
    hours: totals.wait / 3600 / (minutes / 60), // hours lost by everyone in an hour
    trip: trips ? totals.trips.reduce((a, b) => a + b, 0) / trips : 0,
    free: trips ? totals.free / trips : 0,
    trips,
    paths: paths.filter((p) => p.c.path.length > 1).map((p) => ({ dir: p.dir, path: p.c.path })),
  };
}
