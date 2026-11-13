import test from "node:test";
import assert from "node:assert/strict";
import { example, analyze, forest, verify, validate } from "../core.js";
test("default network distinguishes essential, interchangeable and excluded links", () => {
  const r = analyze(example);
  assert.equal(r.baseline.cost, 14);
  assert.equal(r.baseline.components, 1);
  assert.equal(r.unique, false);
  assert.deepEqual(
    r.links.filter((e) => e.classification === "essential").map((e) => e.id),
    ["de", "ef", "fg"],
  );
  assert.deepEqual(
    r.links.filter((e) => e.classification === "excluded").map((e) => e.id),
    ["df", "af"],
  );
  assert.ok(verify(example, r.baseline.selected).ok);
});
test("bridge outage reports connectivity loss instead of a misleading cost saving", () => {
  const edge = analyze(example).links.find((e) => e.id === "fg");
  assert.ok(edge.disconnects);
  assert.equal(edge.removalPenalty, null);
  assert.equal(edge.without.components, 2);
  assert.deepEqual(edge.without.groups.at(-1), ["G"]);
});
test("essential nonbridge has a finite replacement penalty", () => {
  const edge = analyze(example).links.find((e) => e.id === "ef");
  assert.equal(edge.removalPenalty, 4);
  assert.ok(!edge.disconnects);
  assert.equal(edge.without.cost, 18);
});
test("parallel zero-cost links remain distinct interchangeable choices", () => {
  const input = {
    nodes: ["A", "B"],
    edges: [
      { id: "x", a: "A", b: "B", cost: 0 },
      { id: "y", a: "B", b: "A", cost: 0 },
    ],
  };
  const r = analyze(input);
  assert.equal(r.baseline.cost, 0);
  assert.deepEqual(
    r.links.map((e) => e.classification),
    ["interchangeable", "interchangeable"],
  );
});
test("isolated vertices and disconnected networks produce spanning forests", () => {
  const input = {
    nodes: ["A", "B", "C", "D"],
    edges: [{ id: "ab", a: "A", b: "B", cost: 4 }],
  };
  const r = analyze(input);
  assert.equal(r.baseline.components, 3);
  assert.equal(r.unique, true);
  assert.ok(verify(input, ["ab"]).ok);
  assert.equal(analyze({ nodes: ["A"], edges: [] }).baseline.cost, 0);
});
test("independent cycle-property checker rejects costly or invalid trees", () => {
  const bad = ["ab", "ac", "bd", "de", "df", "fg"];
  assert.ok(!verify(example, bad).ok);
  assert.ok(!verify(example, ["ab", "ab"]).ok);
  assert.ok(!verify(example, ["missing"]).ok);
  assert.ok(!verify(example, ["ab"]).ok);
});
test("classification agrees with exhaustive enumeration of 200 small multigraphs", () => {
  let seed = 17;
  const rand = (n) => {
    seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0;
    return seed % n;
  };
  for (let trial = 0; trial < 200; trial++) {
    const nodes = ["A", "B", "C", "D", "E"].slice(0, 2 + rand(4)),
      edges = Array.from({ length: 1 + rand(9) }, (_, i) => {
        const a = rand(nodes.length);
        let b = rand(nodes.length - 1);
        if (b >= a) b++;
        return { id: "e" + i, a: nodes[a], b: nodes[b], cost: rand(5) };
      }),
      input = { nodes, edges },
      r = analyze(input);
    let best = Infinity,
      solutions = [];
    for (let mask = 0; mask < 2 ** edges.length; mask++) {
      const chosen = edges.filter((_, i) => mask & (1 << i));
      const reach = new Map(nodes.map((n) => [n, new Set([n])]));
      let cycle = false;
      for (const e of chosen) {
        if (reach.get(e.a).has(e.b)) {
          cycle = true;
          break;
        }
        const union = new Set([...reach.get(e.a), ...reach.get(e.b)]);
        for (const n of union) reach.set(n, union);
      }
      if (cycle || edges.some((e) => !reach.get(e.a).has(e.b))) continue;
      const cost = chosen.reduce((n, e) => n + e.cost, 0);
      if (cost < best) {
        best = cost;
        solutions = [];
      }
      if (cost === best) solutions.push(chosen.map((e) => e.id));
    }
    assert.equal(r.baseline.cost, best);
    assert.ok(verify(input, r.baseline.selected).ok);
    for (const e of r.links) {
      const count = solutions.filter((s) => s.includes(e.id)).length,
        expected =
          count === solutions.length
            ? "essential"
            : count
              ? "interchangeable"
              : "excluded";
      assert.equal(
        e.classification,
        expected,
        JSON.stringify({ input, e, solutions }),
      );
      if (e.classification !== "excluded")
        assert.ok(verify(input, e.withLink.selected).ok);
    }
    assert.equal(r.unique, solutions.length === 1);
  }
});
test("constraints, immutable input, deterministic tie breaks and bounds", () => {
  const input = structuredClone(example);
  analyze(input);
  assert.deepEqual(input, example);
  assert.throws(() => forest(input, { forced: "ab", forbidden: "ab" }));
  assert.throws(() => forest(input, { forced: "none" }));
  assert.throws(() =>
    validate({ ...input, edges: [{ id: "bad", a: "A", b: "A", cost: 0 }] }),
  );
  assert.throws(() =>
    validate({ ...input, edges: [{ id: "bad", a: "A", b: "B", cost: NaN }] }),
  );
  assert.deepEqual(
    forest(input).selected,
    forest({ ...input, edges: [...input.edges].reverse() }).selected,
  );
});
