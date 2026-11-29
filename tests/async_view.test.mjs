import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import vm from "node:vm";

const source = (
  await readFile(new URL("../web/studio.js", import.meta.url), "utf8")
).replace(/^import[^\n]+\n/, "");

function harness() {
  const elements = new Map();
  const make = () => ({
    value: "",
    hidden: true,
    disabled: false,
    textContent: "",
    children: [],
    dataset: {},
    append(...values) {
      this.children.push(...values);
    },
    replaceChildren(...values) {
      this.children = values;
    },
    setAttribute() {},
    removeAttribute() {},
    addEventListener() {},
    querySelectorAll() {
      return [];
    },
  });
  const element = (id) => {
    if (!elements.has(id)) elements.set(id, make());
    return elements.get(id);
  };
  const pending = [];
  const context = vm.createContext({
    document: { getElementById: element, createElement: make },
    AbortController,
    Blob,
    URL,
    setTimeout,
    window: { scrollTo() {} },
    fetch(path, options) {
      if (path === "/api/study") return new Promise(() => {});
      return new Promise((resolve, reject) =>
        pending.push({
          path,
          options,
          resolve: (body) => resolve({ ok: true, json: async () => body }),
          reject,
        }),
      );
    },
  });
  vm.runInContext(source, context);
  element("query").value = "old query";
  element("algorithm").value = "bm25";
  return {
    context,
    element,
    pending,
    run: (code) => vm.runInContext(code, context),
  };
}

const empty = (query) => ({
  query,
  algorithm: "bm25",
  results: [],
  candidate_count: 0,
  retrieval_ms: 1,
  unknown_terms: [],
});

test("actual search handler rejects late response even when transport ignores abort", async () => {
  const h = harness();
  const first = h.run("performSearch()");
  h.run("invalidate()");
  h.element("query").value = "new query";
  const second = h.run("performSearch()");
  assert.equal(h.pending.length, 2);
  assert.equal(h.pending[0].options.signal.aborted, true);
  h.pending[1].resolve(empty("new query"));
  await second;
  h.pending[0].resolve(empty("old query"));
  await first;
  assert.equal(h.run("result.query"), "new query");
  assert.equal(h.element("search-export").disabled, false);
});

test("actual pending search error cannot replace newer result status", async () => {
  const h = harness();
  const first = h.run("performSearch()");
  h.run("invalidate()");
  const second = h.run("performSearch()");
  h.pending[1].resolve(empty("current"));
  await second;
  h.pending[0].reject(new Error("obsolete network failure"));
  await first;
  assert.equal(h.element("error").hidden, true);
  assert.equal(h.run("result.query"), "current");
});

test("actual context handler fences changed selection and late errors after new query", async () => {
  for (const change of ["selection", "query"]) {
    const h = harness();
    h.run("selected = { id: 'original' }");
    const operation = h.element("context-toggle").onclick();
    if (change === "selection") {
      h.run("selectionRevision++; selected = {id:'new'}");
      h.pending[0].resolve({
        neighbors: [
          { id: "old-neighbor", paragraph_ordinal: 1, text: "obsolete" },
        ],
      });
    } else {
      h.run("invalidate()");
      h.pending[0].reject(new Error("obsolete context failure"));
    }
    await operation;
    assert.equal(h.element("context").hidden, true);
    assert.equal(h.element("context").children.length, 0);
    assert.equal(h.element("error").hidden, true);
  }
});

test("actual dirty-input handler disables both exports immediately", () => {
  const h = harness();
  h.element("search-export").disabled = false;
  h.element("copy-citation").disabled = false;
  h.run("invalidate()");
  assert.equal(h.element("search-export").disabled, true);
  assert.equal(h.element("copy-citation").disabled, true);
  assert.equal(h.run("dirty"), true);
});
