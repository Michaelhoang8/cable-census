import { analyze, verify, example } from "./core.js";
const $ = (id) => document.getElementById(id),
  esc = (s) =>
    String(s).replace(
      /[&<>"']/g,
      (c) =>
        ({
          "&": "&amp;",
          "<": "&lt;",
          ">": "&gt;",
          '"': "&quot;",
          "'": "&#39;",
        })[c],
    );
let report = analyze(example),
  selected = "fg",
  view = "baseline",
  step = report.baseline.trace.length,
  timer = null,
  history = [];
function message(text) {
  $("message").textContent = text;
  $("network-status").textContent = text;
}
function stop() {
  clearInterval(timer);
  timer = null;
  $("play").textContent = "Play construction";
}
const link = () =>
  report.links.find((e) => e.id === selected) || report.links[0];
const scenario = () =>
  view === "baseline" || !link() ? report.baseline : link()[view];
function fields() {
  $("input").value = JSON.stringify(report.input, null, 2);
  $("link").innerHTML = report.links
    .map(
      (e) =>
        `<option value="${esc(e.id)}">${esc(e.id)} · ${esc(e.a)}—${esc(e.b)}</option>`,
    )
    .join("");
  if (link()) {
    $("link").value = link().id;
    selected = link().id;
  }
}
function graph(chosen) {
  const signature = JSON.stringify(report.input),
    svgRoot = $("graph");
  if (svgRoot.dataset.signature === signature) {
    updateEdges(chosen);
    return;
  }
  svgRoot.dataset.signature = signature;
  const nodes = report.input.nodes,
    coords = new Map(
      nodes.map((n, i) => [
        n,
        {
          x:
            360 +
            210 * Math.cos(-Math.PI / 2 + (i * 2 * Math.PI) / nodes.length),
          y:
            270 +
            205 * Math.sin(-Math.PI / 2 + (i * 2 * Math.PI) / nodes.length),
        },
      ]),
    ),
    groups = new Map();
  for (const edge of report.input.edges) {
    const pair = [edge.a, edge.b].sort().join("|");
    if (!groups.has(pair)) groups.set(pair, []);
    groups.get(pair).push(edge.id);
  }
  let svg = "";
  for (const edge of report.input.edges) {
    const pair = [edge.a, edge.b].sort().join("|"),
      group = groups.get(pair),
      index = group.indexOf(edge.id),
      offset = (index - (group.length - 1) / 2) * 35,
      p = coords.get(pair.split("|")[0]),
      q = coords.get(pair.split("|")[1]),
      length = Math.hypot(q.x - p.x, q.y - p.y),
      cx = (p.x + q.x) / 2 - ((q.y - p.y) / length) * offset,
      cy = (p.y + q.y) / 2 + ((q.x - p.x) / length) * offset;
    svg += `<g class="edge" tabindex="0" role="button" data-edge="${esc(edge.id)}" aria-label="Link ${esc(edge.id)}, ${esc(edge.a)} to ${esc(edge.b)}, cost ${edge.cost}"><path class="hit" d="M${p.x},${p.y} Q${cx},${cy} ${q.x},${q.y}"/><path class="link" d="M${p.x},${p.y} Q${cx},${cy} ${q.x},${q.y}"/><text class="edge-label" x="${0.25 * p.x + 0.5 * cx + 0.25 * q.x}" y="${0.25 * p.y + 0.5 * cy + 0.25 * q.y - 5}">${esc(edge.id)} · ${edge.cost}</text></g>`;
  }
  for (const [n, p] of coords)
    svg += `<circle class="node" cx="${p.x}" cy="${p.y}" r="20"/><text class="node-label" x="${p.x}" y="${p.y}">${esc(n)}</text>`;
  $("graph").innerHTML = svg;
  updateEdges(chosen);
}
function render() {
  const edge = link(),
    current = scenario();
  step = Math.min(step, current.trace.length);
  const trace = step ? current.trace[step - 1] : null,
    chosen = trace?.selected ?? [];
  $("cost").textContent = report.baseline.cost.toLocaleString();
  $("components").textContent = report.baseline.components;
  $("unique").textContent = report.unique ? "Unique" : "Alternatives exist";
  $("verified").textContent = verify(report.input, report.baseline.selected).ok
    ? "CYCLE-PROPERTY CHECK PASSED"
    : "VERIFICATION FAILED";
  $("undo").disabled = !history.length;
  $("link").disabled = !edge;
  $("view").disabled = !edge;
  $("price").hidden = !edge;
  $("classification").textContent = edge ? edge.classification : "No links";
  $("explanation").textContent = !edge
    ? "The forest consists of isolated nodes."
    : edge.classification === "essential"
      ? "This link belongs to every optimum."
      : edge.classification === "interchangeable"
        ? "There is an optimum with this link and another without it."
        : "Requiring this link makes the optimum more expensive.";
  $("details").innerHTML = edge
    ? `<dt>Current link cost</dt><dd>${edge.cost}</dd><dt>Remove this link</dt><dd>${edge.disconnects ? "Connectivity lost" : `+${edge.removalPenalty} cost`}</dd><dt>Require this link</dt><dd>+${edge.forcedPenalty} cost</dd>`
    : "";
  if (edge) $("price-value").value = edge.cost;
  $("scenario-title").textContent =
    `${current.cost} cost · ${current.components} component${current.components === 1 ? "" : "s"}`;
  $("scenario-detail").textContent =
    `${current.components > report.baseline.components ? "Connectivity is reduced; this cost is not a replacement cost. " : ""}Final groups: ${current.groups.map((g) => g.join(", ")).join(" / ")}. Scenario totals describe the completed construction.`;
  $("step").max = current.trace.length;
  $("step").value = step;
  $("step").disabled = !current.trace.length;
  $("position").textContent = `${step} / ${current.trace.length}`;
  $("play").disabled = !current.trace.length;
  $("construction").textContent = trace
    ? `${trace.edge}: ${trace.reason}. ${trace.components} component${trace.components === 1 ? "" : "s"}, accumulated cost ${trace.cost}.`
    : "Before construction: every node is separate.";
  $("links").innerHTML = report.links
    .map(
      (e) =>
        `<tr><td>${esc(e.id)}</td><td>${esc(e.a)}—${esc(e.b)}</td><td>${e.cost}</td><td>${e.classification}</td><td>${e.disconnects ? "disconnects" : `+${e.removalPenalty}`}</td><td>+${e.forcedPenalty}</td></tr>`,
    )
    .join("");
  graph(chosen);
}
function change(input) {
  const result = analyze(input);
  history.push(report.input);
  if (history.length > 20) history.shift();
  stop();
  report = result;
  if (!report.links.some((e) => e.id === selected))
    selected = report.links[0]?.id ?? null;
  view = "baseline";
  $("view").value = view;
  step = report.baseline.trace.length;
  fields();
  render();
  message(
    "Network recomputed, including all required-link and outage scenarios.",
  );
}
function choose(id) {
  stop();
  selected = id;
  $("link").value = id;
  step = scenario().trace.length;
  render();
}
$("link").onchange = () => choose($("link").value);
$("view").onchange = () => {
  stop();
  view = $("view").value;
  step = scenario().trace.length;
  render();
};
$("graph").onclick = (e) => {
  const target = e.target.closest("[data-edge]");
  if (target) choose(target.dataset.edge);
};
$("graph").onkeydown = (e) => {
  if (["Enter", " "].includes(e.key)) {
    const target = e.target.closest("[data-edge]");
    if (target) {
      e.preventDefault();
      choose(target.dataset.edge);
      $("graph").querySelector(`[data-edge="${selected}"]`)?.focus();
    }
  }
};
$("price").onsubmit = (e) => {
  e.preventDefault();
  try {
    const input = structuredClone(report.input);
    input.edges.find((e) => e.id === selected).cost = Number(
      $("price-value").value,
    );
    change(input);
  } catch (error) {
    message(error.message);
  }
};
$("apply").onclick = () => {
  try {
    change(JSON.parse($("input").value));
  } catch (error) {
    message(error.message);
  }
};
$("reset").onclick = () => change(structuredClone(example));
$("undo").onclick = () => {
  const input = history.pop();
  if (!input) return;
  stop();
  report = analyze(input);
  view = "baseline";
  $("view").value = view;
  step = report.baseline.trace.length;
  fields();
  render();
  message("Previous network restored.");
};
$("step").oninput = (e) => {
  stop();
  step = Number(e.target.value);
  render();
};
$("play").onclick = () => {
  if (timer) {
    stop();
    return;
  }
  const current = scenario();
  if (!current.trace.length) return;
  if (step === current.trace.length) step = 0;
  $("play").textContent = "Pause";
  render();
  timer = setInterval(() => {
    step++;
    render();
    if (step === current.trace.length) stop();
  }, 650);
};
function download(name, value, type = "application/json") {
  const url = URL.createObjectURL(
      new Blob(
        [type === "application/json" ? JSON.stringify(value, null, 2) : value],
        { type },
      ),
    ),
    a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
$("export").onclick = () =>
  download("cable-census-evidence.json", {
    ...report,
    inspection: { selected, view, step },
    baselineVerification: verify(report.input, report.baseline.selected),
  });
$("save").onclick = () => download("cable-census-network.json", report.input);
$("svg").onclick = () => {
  const styles =
    ".hit{fill:none;stroke:transparent;stroke-width:18}.link{fill:none;stroke:#b99578;stroke-width:2}.edge.chosen .link{stroke:#9b542e;stroke-width:5}.edge.selected .link{stroke:#394c4e;stroke-width:5}.edge.unavailable .link{stroke-dasharray:6 5;opacity:.5}.edge-label{font:11px monospace;fill:#694931;paint-order:stroke;stroke:#eee2d5;stroke-width:4}.node{fill:#fbf6ef;stroke:#9d7252;stroke-width:2}.node-label{font:13px Arial;fill:#573d2b;text-anchor:middle;dominant-baseline:central}";
  download(
    "cable-census-network.svg",
    new XMLSerializer()
      .serializeToString($("graph"))
      .replace(">", `><style>${styles}</style>`),
    "image/svg+xml",
  );
};
$("open").onclick = () => $("file").click();
$("file").onchange = async () => {
  try {
    const file = $("file").files[0];
    if (!file) return;
    if (file.size > 100000) throw Error("Network files must be under 100 KB.");
    change(JSON.parse(await file.text()));
  } catch (error) {
    message(error.message);
  } finally {
    $("file").value = "";
  }
};
fields();
render();

$("network-open").onclick = () => {
  stop();
  $("network-dialog").showModal();
};
$("network-close").onclick = () => $("network-dialog").close();
function updateEdges(chosen) {
  for (const group of $("graph").querySelectorAll("[data-edge]")) {
    const included = chosen.includes(group.dataset.edge),
      was = group.classList.contains("chosen"),
      line = group.querySelector(".link");
    group.classList.toggle("chosen", included);
    group.classList.toggle("selected", selected === group.dataset.edge);
    group.classList.toggle(
      "unavailable",
      view === "without" && selected === group.dataset.edge,
    );
    if (
      included &&
      !was &&
      !matchMedia("(prefers-reduced-motion: reduce)").matches
    ) {
      const length = line.getTotalLength();
      line.animate(
        [
          { strokeDasharray: `${length}`, strokeDashoffset: length },
          { strokeDasharray: `${length}`, strokeDashoffset: 0 },
        ],
        { duration: 420, easing: "ease-out" },
      );
    }
    if (!included)
      line.getAnimations().forEach((animation) => animation.cancel());
  }
}
