// Plan all three streets, test the plans on individual drivers, and pack the page: node greenwave/build.mjs
import { readFileSync, writeFileSync } from "node:fs";
import { design, seeded, sideWait } from "./plan.js";
import { drive } from "./drive.js";

const here = (p) => new URL(p, import.meta.url),
  read = (p) => readFileSync(here(p), "utf8"),
  mean = (a) => a.reduce((x, y) => x + y, 0) / a.length,
  to = (x, n) => +x.toFixed(n);

export function study(corridors) {
  const out = {};
  for (const c of corridors)
    for (const period of ["am", "pm"]) {
      const S = c.signals,
        d = design(S, period),
        rnd = seeded(2026),
        plan = (starts) => ({ cycle: d.cycle, greens: d.greens, starts });
      const met = (starts, seeds) => {
        const r = seeds.map((seed) => drive(S, period, plan(starts), { seed }));
        return Object.fromEntries(["wait", "stops", "hours", "trip", "free"].map((k) => [k, mean(r.map((x) => x[k]))]));
      };
      // no coordination: forty streets whose lights start whenever they happen to
      const loose = Array.from({ length: 40 }, () => S.map(() => Math.floor(rnd() * d.cycle))),
        each = loose.map((s, i) => met(s, [100 + i])),
        seeds = Array.from({ length: 10 }, (_, i) => i + 1);
      const typical = [...each.keys()].sort((a, b) => each[a].hours - each[b].hours)[20];
      const tidy = (r) => ({ wait: to(r.wait, 1), stops: to(r.stops, 3), hours: to(r.hours, 1), trip: Math.round(r.trip), free: Math.round(r.free) });
      out[`${c.id}-${period}`] = {
        cycle: d.cycle,
        greens: d.greens,
        side: to(sideWait(S, period, d.cycle, d.greens).each, 1),
        wave: { starts: d.starts, ...tidy(met(d.starts, seeds)) },
        same: {
          starts: S.map(() => 0),
          ...tidy(
            met(
              S.map(() => 0),
              seeds,
            ),
          ),
        },
        loose: {
          starts: loose[typical],
          ...tidy(Object.fromEntries(["wait", "stops", "hours", "trip", "free"].map((k) => [k, mean(each.map((x) => x[k]))]))),
          best: to(Math.min(...each.map((x) => x.hours)), 1),
        },
      };
    }
  return out;
}

export function page(counts, plans) {
  const code = [read("plan.js"), read("drive.js"), read("page/page.js")]
      .join("\n")
      .replace(/^import .*\n/gm, "")
      .replace(/^export /gm, ""),
    font = readFileSync(here("page/text.woff2")).toString("base64");
  return read("page/source.html")
    .replace("@@TEXT@@", () => font)
    .replace("@@DATA@@", () => JSON.stringify({ corridors: counts.corridors, plans }))
    .replace("@@CODE@@", () => code);
}

if (process.argv[1]?.endsWith("build.mjs")) {
  const counts = JSON.parse(read("counts.json")),
    plans = study(counts.corridors);
  writeFileSync(here("plans.json"), JSON.stringify(plans, null, 1) + "\n");
  writeFileSync(here("index.html"), page(counts, plans));
  for (const [k, p] of Object.entries(plans)) console.log(k, p.cycle, "loose", p.loose, "same", p.same.hours, "wave", p.wave);
}
