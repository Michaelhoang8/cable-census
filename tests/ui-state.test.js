import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import vm from "node:vm";

// Exercise the actual client functions with inert DOM nodes. No browser, HTTP,
// GIS writer or saved review state is involved in these controlled races.
const source = readFileSync(new URL("../web/app.js", import.meta.url), "utf8");
function client() {
  const nodes = new Map();
  function node(id) {
    if (!nodes.has(id))
      nodes.set(id, {
        textContent: "",
        innerHTML: "",
        _value: "",
        get value() {
          return this._value;
        },
        set value(value) {
          this._value = String(value);
        },
        listeners: {},
        classList: { toggle() {} },
        addEventListener(type, callback) {
          this.listeners[type] = callback;
        },
      });
    return nodes.get(id);
  }
  const context = vm.createContext({
    document: {
      getElementById: node,
      querySelectorAll: () => [],
      fonts: { ready: Promise.resolve() },
    },
    ResizeObserver: class {
      observe() {}
    },
    fetch: () => new Promise(() => {}),
    setTimeout: () => 1,
    clearTimeout() {},
  });
  vm.runInContext(source, context);
  return { context, node, run: (code) => vm.runInContext(code, context) };
}
const row = (state) => ({
  id: "publication-one",
  revision: 7,
  state,
  detail: "Controlled fixture detail",
});

for (const state of ["completed", "failed", "interrupted", "cancelled"]) {
  test(`active publication status reaches ${state}`, async () => {
    const c = client();
    c.context.rows = [row(state)];
    c.run('publicationStatus("Building saved revision 7", "publication-one")');
    await c.run("api = async () => rows; loadPublications()");
    assert.match(c.node("publish-status").textContent, new RegExp(state));
    assert.doesNotMatch(c.node("publish-status").textContent, /^Building/);
    assert.equal(c.run("activePublication"), null);
  });
}

test("a delayed terminal poll preserves a newer error", async () => {
  const c = client();
  let finish;
  c.context.waiting = new Promise((resolve) => {
    finish = resolve;
  });
  c.run('publicationStatus("Building", "publication-one")');
  const pending = c.run("api = () => waiting; loadPublications()");
  c.run('publicationStatus("A newer request failed")');
  finish([row("completed")]);
  await pending;
  assert.equal(c.node("publish-status").textContent, "A newer request failed");
});

test("an older failed poll cannot overwrite a newer terminal result", async () => {
  const c = client();
  let reject;
  c.context.waiting = new Promise((_, fail) => {
    reject = fail;
  });
  c.run('publicationStatus("Building", "publication-one")');
  const pending = c.run("api = () => waiting; loadPublications()");
  c.context.rows = [row("completed")];
  await c.run("api = async () => rows; loadPublications()");
  reject(new Error("Old poll error"));
  await pending;
  assert.equal(
    c.node("publish-status").textContent,
    "Saved revision 7 handoff completed. Download is ready.",
  );
});

test("an older running response cannot replace the newer completed list", async () => {
  const c = client();
  let finish;
  c.context.waiting = new Promise((resolve) => {
    finish = resolve;
  });
  c.run('publicationStatus("Building", "publication-one")');
  const pending = c.run("api = () => waiting; loadPublications()");
  c.context.rows = [row("completed")];
  await c.run("api = async () => rows; loadPublications()");
  finish([row("running")]);
  await pending;
  assert.match(c.node("publications").innerHTML, /Download GeoPackage/);
  assert.doesNotMatch(c.node("publications").innerHTML, /Cancel handoff/);
});

test("an unrelated completed publication leaves the active build message", async () => {
  const c = client();
  c.context.rows = [row("completed")];
  c.run('publicationStatus("Building another handoff", "publication-two")');
  await c.run("api = async () => rows; loadPublications()");
  assert.equal(
    c.node("publish-status").textContent,
    "Building another handoff",
  );
});

function inspection(movement) {
  return {
    source_xy: [100, 200],
    review_xy: [100 + movement, 200],
    movement_m: movement,
    flags: [],
    candidates: [],
  };
}

function geometryClient() {
  const c = client(),
    requests = [];
  c.context.initialAnalysis = inspection(0);
  c.context.inspectApi = (path, body) => {
    assert.equal(path, "/api/inspect");
    return new Promise((resolve, reject) => {
      requests.push({ body, resolve, reject });
    });
  };
  c.run(`
    selected = "fixture-signal";
    asset = {};
    ready = true;
    meta = {signals: [{id: selected, name: "Controlled fixture"}]};
    analysis = initialAnalysis;
    api = inspectApi;
    drawMaps = () => {};
  `);
  c.node("decision").value = "propose";
  c.node("easting").value = "100";
  c.node("northing").value = "200";
  c.run("renderAnalysis()");
  return { ...c, requests };
}

test("typing a note preserves the pending nudge inspection", async () => {
  const c = geometryClient();
  const pending = c.node("nudge").onclick();
  assert.deepEqual(Array.from(c.requests[0].body.proposed), [105, 200]);
  c.node("note").value = "Authored note entered while the response is pending";
  c.node("note").listeners.input();
  c.requests[0].resolve(inspection(5));
  await pending;
  assert.match(c.node("movement").textContent, /^5\.00 m/);
  assert.equal(c.run("analysis.movement_m"), 5);
  assert.equal(c.run("dirty"), true);
  assert.equal(
    c.node("note").value,
    "Authored note entered while the response is pending",
  );
});

test("a newer coordinate edit invalidates the older inspection", async () => {
  const c = geometryClient();
  const pending = c.node("nudge").onclick();
  c.node("easting").value = "115";
  c.node("easting").listeners.input();
  c.requests[0].resolve(inspection(5));
  await pending;
  assert.equal(c.node("easting").value, "115");
  assert.equal(c.run("analysis.movement_m"), 0);
  assert.equal(
    c.node("draft-state").textContent,
    "Uninspected coordinate draft",
  );
  assert.match(c.node("status").textContent, /Inspect proposal/);
});

test("out-of-order nudge responses cannot replace the newest geometry", async () => {
  const c = geometryClient();
  const first = c.node("nudge").onclick();
  const second = c.node("nudge").onclick();
  c.requests[1].resolve(inspection(10));
  await second;
  c.requests[0].resolve(inspection(5));
  await first;
  assert.equal(c.run("analysis.movement_m"), 10);
  assert.match(c.node("movement").textContent, /^10\.00 m/);
});

test("changing the decision fences the pending proposal inspection", async () => {
  const c = geometryClient();
  const first = c.node("nudge").onclick();
  c.node("decision").value = "keep";
  const second = c.node("decision").onchange();
  assert.equal(c.requests[1].body.proposed, null);
  c.requests[1].resolve(inspection(0));
  await second;
  c.requests[0].resolve(inspection(5));
  await first;
  assert.equal(c.run("analysis.movement_m"), 0);
  assert.equal(c.node("movement").textContent, "Publisher coordinate retained");
});
