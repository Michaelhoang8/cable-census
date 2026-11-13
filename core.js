const validId = (x) =>
  typeof x === "string" && /^[A-Za-z][A-Za-z0-9_-]{0,15}$/.test(x);
export const example = {
  nodes: ["A", "B", "C", "D", "E", "F", "G"],
  edges: [
    { id: "ab", a: "A", b: "B", cost: 2 },
    { id: "ac", a: "A", b: "C", cost: 2 },
    { id: "bc", a: "B", b: "C", cost: 2 },
    { id: "bd", a: "B", b: "D", cost: 3 },
    { id: "cd", a: "C", b: "D", cost: 3 },
    { id: "de", a: "D", b: "E", cost: 1 },
    { id: "ef", a: "E", b: "F", cost: 4 },
    { id: "df", a: "D", b: "F", cost: 8 },
    { id: "af", a: "A", b: "F", cost: 12 },
    { id: "fg", a: "F", b: "G", cost: 2 },
  ],
};
export function validate(raw) {
  if (
    !raw ||
    !Array.isArray(raw.nodes) ||
    raw.nodes.length < 1 ||
    raw.nodes.length > 20 ||
    raw.nodes.some((x) => !validId(x)) ||
    new Set(raw.nodes).size !== raw.nodes.length
  )
    throw Error(
      "Use 1–20 unique ASCII node names, beginning with a letter, at most 16 characters.",
    );
  if (
    !Array.isArray(raw.edges) ||
    raw.edges.length > 80 ||
    raw.edges.some(
      (e) =>
        !e ||
        !validId(e.id) ||
        !raw.nodes.includes(e.a) ||
        !raw.nodes.includes(e.b) ||
        e.a === e.b ||
        !Number.isInteger(e.cost) ||
        e.cost < 0 ||
        e.cost > 1000000,
    ) ||
    new Set(raw.edges.map((e) => e.id)).size !== raw.edges.length
  )
    throw Error(
      "Use at most 80 uniquely named undirected links, distinct known endpoints, and integer costs 0–1000000.",
    );
  return {
    nodes: [...raw.nodes],
    edges: raw.edges.map(({ id, a, b, cost }) => ({ id, a, b, cost })),
  };
}
class DSU {
  constructor(nodes) {
    this.parents = new Map(nodes.map((n) => [n, n]));
    this.count = nodes.length;
  }
  find(x) {
    while (this.parents.get(x) !== x) {
      this.parents.set(x, this.parents.get(this.parents.get(x)));
      x = this.parents.get(x);
    }
    return x;
  }
  join(a, b) {
    a = this.find(a);
    b = this.find(b);
    if (a === b) return false;
    this.parents.set(b, a);
    this.count--;
    return true;
  }
}
export function forest(raw, { forbidden = null, forced = null } = {}) {
  const input = validate(raw);
  for (const id of [forbidden, forced])
    if (id !== null && !input.edges.some((e) => e.id === id))
      throw Error("Unknown constraint link.");
  if (forced !== null && forced === forbidden)
    throw Error("A link cannot be both required and unavailable.");
  const dsu = new DSU(input.nodes),
    selected = [],
    trace = [];
  let cost = 0;
  const ordered = [...input.edges].sort(
    (a, b) => a.cost - b.cost || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0),
  );
  if (forced !== null) {
    const edge = input.edges.find((e) => e.id === forced);
    dsu.join(edge.a, edge.b);
    selected.push(edge.id);
    cost += edge.cost;
    trace.push({
      edge: edge.id,
      accepted: true,
      reason: "required",
      cost,
      components: dsu.count,
      selected: [...selected],
    });
  }
  for (const edge of ordered) {
    if (edge.id === forced) continue;
    const accepted = edge.id !== forbidden && dsu.join(edge.a, edge.b);
    if (accepted) {
      selected.push(edge.id);
      cost += edge.cost;
    }
    trace.push({
      edge: edge.id,
      accepted,
      reason:
        edge.id === forbidden
          ? "unavailable"
          : accepted
            ? "joins components"
            : "would form a cycle",
      cost,
      components: dsu.count,
      selected: [...selected],
    });
  }
  const groups = [];
  for (const n of input.nodes) {
    const root = dsu.find(n);
    let group = groups.find((g) => g.root === root);
    if (!group) {
      group = { root, nodes: [] };
      groups.push(group);
    }
    group.nodes.push(n);
  }
  return {
    cost,
    components: dsu.count,
    selected,
    groups: groups.map((g) => g.nodes),
    trace,
  };
}
export function analyze(raw) {
  const input = validate(raw),
    baseline = forest(input),
    links = input.edges.map((edge) => {
      const without = forest(input, { forbidden: edge.id }),
        withLink = forest(input, { forced: edge.id }),
        disconnects = without.components > baseline.components,
        critical = disconnects || without.cost > baseline.cost,
        eligible =
          withLink.cost === baseline.cost &&
          withLink.components === baseline.components;
      return {
        ...edge,
        classification: critical
          ? "essential"
          : eligible
            ? "interchangeable"
            : "excluded",
        inBaseline: baseline.selected.includes(edge.id),
        disconnects,
        removalPenalty: disconnects ? null : without.cost - baseline.cost,
        forcedPenalty: withLink.cost - baseline.cost,
        without,
        withLink,
      };
    });
  return {
    format: "cable-census-evidence-v1",
    input,
    baseline,
    unique: links.every((e) => e.classification !== "interchangeable"),
    links,
  };
}
export function verify(raw, chosen) {
  const input = validate(raw),
    errors = [],
    ids = new Set(chosen);
  if (ids.size !== chosen.length) errors.push("Duplicate selected link.");
  const edges = chosen.map((id) => input.edges.find((e) => e.id === id));
  if (edges.some((e) => !e))
    return { ok: false, errors: ["Unknown selected link."] };
  const dsu = new DSU(input.nodes);
  for (const e of edges)
    if (!dsu.join(e.a, e.b)) errors.push("Selected links contain a cycle.");
  for (const e of input.edges)
    if (dsu.find(e.a) !== dsu.find(e.b))
      errors.push("Selected forest does not span an input component.");
  const adjacency = new Map(input.nodes.map((n) => [n, []]));
  for (const e of edges) {
    adjacency.get(e.a).push({ to: e.b, cost: e.cost });
    adjacency.get(e.b).push({ to: e.a, cost: e.cost });
  }
  for (const e of input.edges.filter((e) => !ids.has(e.id))) {
    const stack = [{ node: e.a, parent: null, max: 0 }],
      seen = new Set();
    let pathMax = null;
    while (stack.length) {
      const p = stack.pop();
      if (seen.has(p.node)) continue;
      seen.add(p.node);
      if (p.node === e.b) {
        pathMax = p.max;
        break;
      }
      for (const next of adjacency.get(p.node))
        if (next.to !== p.parent)
          stack.push({
            node: next.to,
            parent: p.node,
            max: Math.max(p.max, next.cost),
          });
    }
    if (pathMax !== null && e.cost < pathMax)
      errors.push(`Replacing a path edge with ${e.id} lowers cost.`);
  }
  return { ok: errors.length === 0, errors: [...new Set(errors)] };
}
