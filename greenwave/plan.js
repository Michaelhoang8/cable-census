// Timing plans for a street of signals: one shared cycle, how long each street gets, and when each main-street
// green starts. The starts are found by following platoons of traffic from light to light, both ways at once.

export const RULES = {
  speed: 50 / 3.6, // metres a second
  flow: 0.5, // vehicles a second a lane can discharge
  lanes: 2, // lanes each way on the main street
  busy: 1000, // a side street with more cars an hour than this has three lanes each way, otherwise two
  truck: 2, // cars one truck or bus counts as
  change: 6, // yellow and all-red after each green
  late: 2, // green lost while the queue gets moving
  bonus: 3, // yellow that drivers still use
  full: 0.9, // the most of its capacity a green may use
  walk: 7,
  pace: 1.2, // metres a second on the flashing hand
  acrossMain: 24,
  acrossSide: 15,
  stop: 8, // seconds of waiting one stop is counted as
};
const SIDES = "news",
  TURNS = "ltr";
const round = (x) => Math.floor(x + 0.5);

/** Which way each movement at a light feeds the street. +1 is eastbound. */
export const FEED = {
  1: { in: "w", from: ["nl", "sr"] },
  "-1": { in: "e", from: ["nr", "sl"] },
};

const cars = (c, leg, hv = true) => [...TURNS].reduce((a, t) => a + c[leg + t][0] + (hv ? (RULES.truck - 1) * c[leg + t][1] : 0), 0);

const sideLanes = (count, R) => R.lanes + (cars(count, "n", false) > R.busy || cars(count, "s", false) > R.busy ? 1 : 0);

/** Seconds of green each street needs at one light, for a given cycle. */
export function needs(count, cycle, R = RULES) {
  const y = (legs, lanes = R.lanes) => Math.max(...legs.map((l) => cars(count, l))) / (R.flow * lanes * 3600),
    green = (share) => (share * cycle) / R.full + R.late - R.bonus;
  return {
    main: Math.ceil(Math.max(green(y("we".split(""))), R.walk + R.acrossSide / R.pace)),
    side: Math.ceil(Math.max(green(y("ns".split(""), sideLanes(count, R))), R.walk + R.acrossMain / R.pace)),
  };
}

/** The green split at every light. The side street gets what it needs and the main street gets the rest. */
export function split(signals, period, cycle, R = RULES) {
  return signals.map((s) => {
    const n = needs(s[period], cycle, R);
    if (n.main + n.side + 2 * R.change > cycle) return null;
    return { main: cycle - n.side - 2 * R.change, side: n.side };
  });
}

/** Hourly flows along the street, joined up. Counts from different days never quite match, so whatever is
 *  missing between two lights joins or leaves between them. */
export function flows(signals, period, dir) {
  const { in: leg, from } = FEED[dir],
    order = dir > 0 ? signals : [...signals].reverse(),
    c = order.map((s) => s[period]);
  return order.map((s, i) => {
    const arrive = cars(c[i], leg, false),
      through = c[i][leg + "t"][0],
      join = from.reduce((a, m) => a + c[i][m][0], 0),
      next = i + 1 < c.length ? cars(c[i + 1], leg, false) : through + join,
      gap = i + 1 < c.length ? Math.abs(order[i + 1].at - s.at) : 0;
    return { arrive, through, join, extra: next - through - join, gap };
  });
}

const room = Array.from({ length: 4 }, () => new Float64Array(200)); // reused, because the search calls this thousands of times

/** Seconds waited and stops made on the main street in one hour, following a repeating cycle of traffic. */
export function follow(signals, period, cycle, greens, starts, R = RULES) {
  const n = signals.length,
    cap = R.flow * R.lanes,
    wrap = (t) => ((t % cycle) + cycle) % cycle;
  let wait = 0,
    stops = 0;
  for (const dir of [1, -1]) {
    const F = signals.memo?.[dir] ?? flows(signals, period, dir);
    let [coming, next, out, send] = room;
    coming.fill(F[0].arrive / 3600, 0, cycle);
    for (let i = 0; i < n; i++) {
      const k = dir > 0 ? i : n - 1 - i,
        opens = wrap(starts[k] + R.late),
        g = greens[k].main + R.bonus - R.late;
      // the queue at the light, run twice round so that it settles
      let q = 0;
      for (let turn = 0; turn < 2; turn++)
        for (let t = 0, p = cycle - opens; t < cycle; t++, p++) {
          if (p >= cycle) p -= cycle;
          const go = p < g,
            a = coming[t],
            have = q + a,
            left = go ? (have < cap ? have : cap) : 0;
          if (turn) {
            wait += have - left;
            if (q > 0.01 || !go) stops += a;
            out[t] = left;
          }
          q = have - left;
        }
      if (i + 1 === n) break;
      // send them on: some turn off, side traffic joins during its own green, and the platoon spreads out
      const f = F[i],
        base = f.through + f.join,
        scale = f.extra < 0 ? (base + f.extra) / base : 1,
        keep = (f.through / Math.max(f.arrive, 1)) * scale,
        side = greens[k].side,
        joins = ((f.join / 3600) * cycle * scale) / side,
        open = wrap(starts[k] + greens[k].main + R.change),
        trip = f.gap / R.speed,
        lag = round(0.9 * trip) % cycle,
        smooth = 1 / (1 + 0.12 * trip),
        steady = Math.max(f.extra, 0) / 3600;
      for (let t = 0; t < cycle; t++) send[t] = out[t] * keep;
      for (let t = 0, p = open; t < side; t++, p++) send[p >= cycle ? p - cycle : p] += joins;
      let v = (base * scale) / 3600;
      for (let turn = 0; turn < 2; turn++)
        for (let t = 0, p = lag; t < cycle; t++, p++) {
          if (p >= cycle) p -= cycle;
          v += smooth * (send[t] - v);
          next[p] = v + steady;
        }
      [coming, next] = [next, coming];
    }
  }
  const hour = 3600 / cycle;
  return { wait: wait * hour, stops: stops * hour, cost: (wait + R.stop * stops) * hour };
}

/** Repeatable random numbers from 0 to 1. */
export const seeded = (s) => () => ((s = (s * 48271) % 2147483647), s / 2147483647);

/** Move one light at a time, then everything past it together, until nothing helps. Try several beginnings. */
export function coordinate(signals, period, cycle, greens, tries = 6) {
  const rnd = seeded(7),
    n = signals.length;
  signals.memo = Object.fromEntries([1, -1].map((d) => [d, flows(signals, period, d)]));
  const cost = (s) => follow(signals, period, cycle, greens, s).cost;
  let best = null;
  for (let k = 0; k < tries; k++) {
    let s = signals.map((x) => (k === 0 ? 0 : k === 1 ? round(x.at / RULES.speed) % cycle : Math.floor(rnd() * cycle))),
      c = cost(s);
    for (let better = true; better; ) {
      better = false;
      for (const group of [false, true])
        for (let i = 1; i < n; i++) {
          let pick = null;
          for (let d = 1; d < cycle; d++) {
            const t = s.map((v, j) => (j === i || (group && j > i) ? (v + d) % cycle : v)),
              e = cost(t);
            if (e < c - 1e-6) {
              c = e;
              pick = t;
            }
          }
          if (pick) {
            s = pick;
            better = true;
          }
        }
    }
    if (!best || c < best.cost - 1e-6) best = { starts: s, cost: c };
  }
  delete signals.memo;
  return best;
}

/** Average seconds a side-street driver waits, by Webster's formula. */
export function sideWait(signals, period, cycle, greens, R = RULES) {
  let wait = 0,
    all = 0;
  signals.forEach((s, i) => {
    for (const leg of "ns") {
      const q = cars(s[period], leg, false),
        g = greens[i].side + R.bonus - R.late,
        cap = R.flow * sideLanes(s[period], R) * 3600,
        x = Math.min((cars(s[period], leg) * cycle) / (cap * g), 0.99);
      if (!q) continue;
      const v = q / 3600;
      wait += q * ((cycle * (1 - g / cycle) ** 2) / (2 * (1 - (x * g) / cycle)) + (x * x) / (2 * v * (1 - x)));
      all += q;
    }
  });
  return { wait, cars: all, each: wait / all };
}

/** Try every sensible shared cycle and keep the one that costs everybody least. */
export function design(signals, period, cycles = [70, 80, 90, 100, 110, 120, 130, 140]) {
  let best = null;
  const tried = [];
  for (const cycle of cycles) {
    const greens = split(signals, period, cycle);
    if (greens.includes(null)) continue;
    const c = coordinate(signals, period, cycle, greens, 3),
      side = sideWait(signals, period, cycle, greens).wait;
    tried.push({ cycle, cost: c.cost + side });
    if (!best || c.cost + side < best.total) best = { cycle, greens, total: c.cost + side };
  }
  const { starts, cost } = coordinate(signals, period, best.cycle, best.greens, 12);
  return { cycle: best.cycle, greens: best.greens, starts, cost, tried };
}
