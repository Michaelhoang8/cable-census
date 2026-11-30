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
        addEventListener() {},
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
