import { pieces, rankLabel, signed } from "./view.js";

const $ = (id) => document.getElementById(id);
const names = {
  bm25: "BM25",
  tfidf: "TF-IDF cosine",
  reranker: "Learned reranker",
  without_position: "Without position",
};
let metadata,
  result,
  selected,
  reference = null;
let searchRevision = 0,
  selectionRevision = 0,
  caseRevision = 0;
let searchController = null,
  activeView = "search",
  dirty = true;
let caseOffset = 0,
  caseTotal = 0;

function node(tag, text, className) {
  const element = document.createElement(tag);
  if (text !== undefined) element.textContent = text;
  if (className) element.className = className;
  return element;
}
function problem(error) {
  $("error").textContent = error.message;
  $("error").hidden = false;
}
async function request(path, options = {}) {
  const response = await fetch(path, options);
  const data = await response.json();
  if (!response.ok)
    throw new Error(data.error || `Request failed: ${response.status}`);
  if (
    metadata &&
    data.fingerprint &&
    data.fingerprint !== metadata.fingerprint
  ) {
    throw new Error("Corpus or model changed. Reload before continuing.");
  }
  return data;
}
function exportJSON(value, filename) {
  const url = URL.createObjectURL(
    new Blob([JSON.stringify(value, null, 2) + "\n"], {
      type: "application/json",
    }),
  );
  const anchor = node("a");
  anchor.href = url;
  anchor.download = filename;
  anchor.click();
  setTimeout(() => URL.revokeObjectURL(url), 20000);
}
function view(name) {
  activeView = name;
  $("search-view").hidden = name !== "search";
  $("evaluation-view").hidden = name !== "evaluation";
  $("search-tab").setAttribute("aria-pressed", String(name === "search"));
  $("evaluation-tab").setAttribute(
    "aria-pressed",
    String(name === "evaluation"),
  );
  if (name === "evaluation") loadCases();
}
$("search-tab").onclick = () => view("search");
$("evaluation-tab").onclick = () => view("evaluation");

function invalidate() {
  searchRevision++;
  searchController?.abort();
  dirty = true;
  $("search-export").disabled = true;
  $("copy-citation").disabled = true;
  $("search-status").textContent = "Query changed · search to update results";
  $("search-submit").disabled = false;
}
$("query").addEventListener("input", invalidate);
$("algorithm").onchange = () =>
  performSearch(!dirty && reference ? reference.case.id : null);
$("search-form").onsubmit = (event) => {
  event.preventDefault();
  performSearch();
};

async function performSearch(caseId = null) {
  const revision = ++searchRevision;
  searchController?.abort();
  searchController = new AbortController();
  const signal = searchController.signal;
  const selectionAtStart = selectionRevision;
  const query = $("query").value;
  const algorithm = $("algorithm").value;
  dirty = true;
  reference = null;
  $("search-export").disabled = true;
  $("copy-citation").disabled = true;
  $("search-submit").disabled = true;
  $("search-status").textContent = "Retrieving passages";
  $("error").hidden = true;
  view("search");
  try {
    const ref = caseId
      ? await request("/api/study/case/" + encodeURIComponent(caseId), {
          signal,
        })
      : null;
    const answer = await request("/api/study/search", {
      method: "POST",
      signal,
      headers: {
        "Content-Type": "application/json",
        "X-Portfolio-Client": "browser",
      },
      body: JSON.stringify({ query, algorithm, top_k: 10 }),
    });
    if (revision !== searchRevision) return;
    result = answer;
    reference = ref;
    dirty = false;
    $("search-export").disabled = false;
    $("result-count").textContent =
      `${answer.results.length} of ${answer.candidate_count}`;
    $("search-status").textContent =
      `${answer.candidate_count} candidates · ${answer.retrieval_ms.toFixed(1)} ms` +
      (answer.unknown_terms.length
        ? ` · ${answer.unknown_terms.length} unseen terms`
        : "");
    $("results").replaceChildren();
    for (const item of answer.results) {
      const button = node("button", undefined, "result");
      button.setAttribute("role", "listitem");
      button.setAttribute("aria-pressed", "false");
      button.dataset.id = item.id;
      button.append(node("span", String(item.rank).padStart(2, "0"), "rank"));
      const content = node("div");
      content.append(
        node("h2", item.title.replaceAll("_", " ")),
        node("p", item.text),
        node("small", `Score ${item.score.toFixed(3)}`),
      );
      button.append(content);
      button.onclick = () => select(item);
      $("results").append(button);
    }
    if (!answer.results.length) {
      $("results").append(
        node("p", "No searchable overlap in this corpus.", "scope-note"),
      );
      selected = null;
      selectionRevision++;
      $("reader-position").textContent = "";
      $("reader-title").textContent = "No matching passage";
      $("reader-text").replaceChildren();
      $("reader-meta").textContent = "No answer was generated.";
      $("context").hidden =
        $("explanation").hidden =
        $("reference-note").hidden =
          true;
      $("context-toggle").disabled = $("explain-toggle").disabled = true;
      $("citation-detail").textContent = "";
      $("source-hash").textContent = "";
      $("article-link").removeAttribute("href");
    } else if (
      selectionAtStart === selectionRevision &&
      activeView === "search"
    ) {
      select(answer.results[0]);
    }
  } catch (error) {
    if (revision === searchRevision && error.name !== "AbortError") {
      problem(error);
      $("search-status").textContent = "Search failed · retained prior view";
    }
  } finally {
    if (revision === searchRevision) $("search-submit").disabled = false;
  }
}

function select(item) {
  selectionRevision++;
  selected = item;
  $("results")
    .querySelectorAll("button")
    .forEach((button) =>
      button.setAttribute(
        "aria-pressed",
        String(button.dataset.id === item.id),
      ),
    );
  $("reader-position").textContent = item.rank
    ? `Result ${item.rank} · ${names[result.algorithm]}`
    : "Known reference passage";
  $("reader-title").textContent = item.title.replaceAll("_", " ");
  $("reader-meta").textContent =
    `Paragraph ${item.citation.paragraph_ordinal + 1} · ${Array.from(item.text).length.toLocaleString()} characters · frozen dataset text`;
  $("reader-text").replaceChildren(
    ...pieces(item.text, item.highlights || []).map((part) =>
      node(part.marked ? "mark" : "span", part.text),
    ),
  );
  $("context").replaceChildren();
  $("context").hidden = true;
  $("explanation").hidden = true;
  $("context-toggle").disabled = false;
  $("explain-toggle").disabled = !item.features;
  $("copy-citation").disabled = dirty;
  $("article-link").href = item.citation.article_url;
  $("citation-detail").textContent =
    `SQuAD 1.1 / ${item.citation.source} / article ${item.citation.article_ordinal + 1} / paragraph ${item.citation.paragraph_ordinal + 1} · CC BY-SA 4.0`;
  $("source-hash").textContent = `Text SHA-256 ${item.citation.text_sha256}`;
  showReference();
  if (item.features) explain(item);
}
function showReference() {
  $("reference-note").replaceChildren();
  $("reference-note").hidden = !reference;
  if (!reference) return;
  const same = selected.id === reference.case.expected_id;
  $("reference-note").append(
    node("strong", same ? "Known parent passage" : "This result is unjudged"),
    node(
      "span",
      same
        ? "Publisher answer spans: " +
            [...new Set(reference.reference_answers.map((a) => a.text))].join(
              " / ",
            )
        : reference.case.metrics[result.algorithm].rank === null
          ? "The known parent is absent from this method’s candidate list. Other relevant passages may exist."
          : `The known parent ranks ${rankLabel(reference.case.metrics[result.algorithm].rank)} with this method. Other relevant passages may exist.`,
    ),
  );
  if (!same) {
    const button = node("button", "Open known parent");
    const expected = reference.case.expected_id;
    button.onclick = async () => {
      const revision = ++selectionRevision;
      const requestRevision = searchRevision;
      try {
        const data = await request("/api/study/passage/" + expected);
        if (
          revision !== selectionRevision ||
          requestRevision !== searchRevision
        )
          return;
        select({ ...data.passage, citation: data.citation, highlights: [] });
      } catch (error) {
        if (
          revision === selectionRevision &&
          requestRevision === searchRevision
        )
          problem(error);
      }
    };
    $("reference-note").append(button);
  }
}
function explain(item) {
  $("score-total").textContent = `Score ${item.score.toFixed(5)}`;
  const learned = item.model_contributions;
  $("score-note").textContent = learned
    ? "Standardized feature × fitted weight. Signed contributions sum to the ranking score; this is not a probability."
    : result.algorithm === "bm25"
      ? "Each matching term contributes to the BM25 sum."
      : "TF-IDF cosine is the normalized dot product. BM25 term details below are a separate comparison.";
  let values = learned
    ? Object.entries(learned)
    : item.terms.map((term) => [term.term, term.bm25_contribution]);
  if (result.algorithm === "tfidf") values = [["TF-IDF cosine", item.score]];
  values.sort((a, b) => Math.abs(b[1]) - Math.abs(a[1]));
  const maximum = Math.max(
    1e-12,
    ...values.map(([, value]) => Math.abs(value)),
  );
  $("contributions").replaceChildren();
  for (const [label, value] of values) {
    const row = node("div", undefined, "contribution");
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("viewBox", "0 0 200 15");
    const line = document.createElementNS(svg.namespaceURI, "line");
    for (const [key, v] of Object.entries({
      x1: 100,
      x2: 100,
      y1: 0,
      y2: 15,
      stroke: "#73766b",
    }))
      line.setAttribute(key, v);
    const bar = document.createElementNS(svg.namespaceURI, "rect");
    const width = (Math.abs(value) / maximum) * 95;
    for (const [key, v] of Object.entries({
      x: value < 0 ? 100 - width : 100,
      y: 4,
      width,
      height: 7,
      fill: value < 0 ? "#e9a6a1" : "#d2e887",
    }))
      bar.setAttribute(key, v);
    svg.append(line, bar);
    row.append(
      node("span", label.replaceAll("_", " ")),
      svg,
      node("output", signed(value)),
    );
    $("contributions").append(row);
  }
  $("term-table").replaceChildren(
    table(
      ["Term", "TF", "DF", "BM25"],
      item.terms.map((t) => [
        t.term,
        t.term_frequency,
        t.document_frequency,
        t.bm25_contribution.toFixed(4),
      ]),
    ),
  );
}
$("context-toggle").onclick = async () => {
  if (!selected) return;
  if (!$("context").hidden) {
    $("context").hidden = true;
    return;
  }
  const revision = selectionRevision,
    requestRevision = searchRevision;
  try {
    const data = await request("/api/study/passage/" + selected.id);
    if (revision !== selectionRevision || requestRevision !== searchRevision)
      return;
    $("context").replaceChildren();
    for (const item of data.neighbors) {
      if (item.id !== selected.id)
        $("context").append(
          node("h3", `Paragraph ${item.paragraph_ordinal + 1}`),
          node("p", item.text),
        );
    }
    if (!$("context").childElementCount)
      $("context").append(
        node("p", "No adjacent paragraph in this dataset article."),
      );
    $("context").hidden = false;
  } catch (error) {
    if (revision === selectionRevision && requestRevision === searchRevision)
      problem(error);
  }
};
$("explain-toggle").onclick = () => {
  $("explanation").hidden = !$("explanation").hidden;
};
$("search-export").onclick = () => {
  if (!dirty && result) exportJSON(result, "retrieval-studio-results.json");
};
$("copy-citation").onclick = () => {
  if (!dirty && selected)
    exportJSON(
      { ...selected.citation, text: selected.text },
      "retrieval-studio-citation.json",
    );
};

function table(headers, rows) {
  const root = node("table"),
    head = node("thead"),
    body = node("tbody"),
    tr = node("tr");
  headers.forEach((label) => tr.append(node("th", label)));
  head.append(tr);
  rows.forEach((values) => {
    const row = node("tr");
    values.forEach((value) => row.append(node("td", value)));
    body.append(row);
  });
  root.append(head, body);
  return root;
}
function showEvaluation() {
  const report = metadata.report;
  $("evaluation-scope").textContent =
    `${report.heldout_queries.toLocaleString()} held-out questions from ${report.heldout_articles} article titles. The publisher's parent paragraph is one known positive; other results are unjudged. These are retrieval measurements, not SQuAD answer scores.`;
  const methods = ["tfidf", "bm25", "reranker", "without_position"];
  const rendered = table(
    [
      "Method",
      "Hit@1",
      "Hit@5",
      "Hit@10",
      "MRR@10",
      "nDCG@10",
      "Candidate hit@40",
    ],
    methods.map((method) => {
      const m = report.metrics[method];
      return [
        names[method],
        ...["hit1", "hit5", "hit10"].map(
          (key) => (100 * m[key]).toFixed(1) + "%",
        ),
        m.mrr10.toFixed(4),
        m.ndcg10.toFixed(4),
        (100 * m.candidate_hit).toFixed(1) + "%",
      ];
    }),
  );
  rendered.querySelectorAll("tbody tr")[
    methods.indexOf(metadata.default)
  ].className = "selected";
  $("metrics-table").replaceChildren(rendered);
  const interval = report.paired_cluster_intervals.find(
    (row) => row.method === "reranker",
  );
  $("interval").textContent =
    `Reranker − BM25 MRR@10: ${signed(interval.estimate, 4)} · 95% article-cluster interval [${signed(interval.percentile95[0], 4)}, ${signed(interval.percentile95[1], 4)}]. Conditional on this fixed corpus and model.`;
  const m = metadata.model;
  $("model-provenance").replaceChildren(
    node(
      "p",
      `${metadata.corpus.selected_queries.train.toLocaleString()} training queries / ${metadata.corpus.selected_articles.train} titles; ${metadata.corpus.selected_queries.tuning} tuning queries / ${metadata.corpus.selected_articles.tuning} titles. Held-out titles are from the official development partition.`,
    ),
    node(
      "p",
      `${m.training_pairs.toLocaleString()} pairwise examples. Train-only feature scaling; regularization chosen on tuning MRR@10. Default ${names[m.default]} was frozen before held-out evaluation.`,
    ),
    node("p", m.training_contract),
    node("code", `Model/corpus fingerprint ${metadata.fingerprint}`),
  );
}
async function loadCases() {
  const revision = ++caseRevision;
  try {
    const data = await request(
      `/api/study/cases?stage=${encodeURIComponent($("case-filter").value)}&offset=${caseOffset}&limit=30`,
    );
    if (revision !== caseRevision) return;
    caseTotal = data.total;
    $("case-count").textContent = `${caseTotal} questions`;
    $("case-list").replaceChildren();
    for (const item of data.rows) {
      const button = node("button", undefined, "case"),
        text = node("div");
      text.append(
        node("strong", item.query),
        node("small", item.title.replaceAll("_", " ")),
      );
      const before = item.metrics.bm25,
        after = item.metrics.reranker;
      const change = after.mrr10 - before.mrr10;
      const original = node(
          "span",
          before.rank === null ? "absent" : `#${rankLabel(before.rank)}`,
        ),
        current = node(
          "span",
          after.rank === null ? "absent" : `#${rankLabel(after.rank)}`,
          change > 0 ? "improved" : change < 0 ? "regressed" : "",
        );
      original.title = "BM25 rank";
      current.title = "Learned reranker rank";
      button.append(
        text,
        original,
        current,
        node("span", item.failure_stage.replaceAll("_", " "), "stage"),
      );
      button.onclick = () => {
        $("query").value = item.query;
        $("algorithm").value = metadata.default;
        performSearch(item.id);
        window.scrollTo({ top: 0, behavior: "instant" });
      };
      $("case-list").append(button);
    }
    $("case-page").textContent = caseTotal
      ? `${caseOffset + 1}–${Math.min(caseOffset + 30, caseTotal)} of ${caseTotal}`
      : "No matching questions";
    $("case-prev").disabled = caseOffset === 0;
    $("case-next").disabled = caseOffset + 30 >= caseTotal;
  } catch (error) {
    if (revision === caseRevision) problem(error);
  }
}
$("case-filter").onchange = () => {
  caseOffset = 0;
  loadCases();
};
$("case-prev").onclick = () => {
  caseOffset = Math.max(0, caseOffset - 30);
  loadCases();
};
$("case-next").onclick = () => {
  if (caseOffset + 30 < caseTotal) {
    caseOffset += 30;
    loadCases();
  }
};
request("/api/study")
  .then((data) => {
    metadata = data;
    $("corpus-label").textContent =
      `${data.passages.toLocaleString()} passages · SQuAD 1.1`;
    $("fingerprint").textContent =
      `Corpus/model ${data.fingerprint.slice(0, 12)}`;
    $("algorithm").value = data.default;
    showEvaluation();
    performSearch();
  })
  .catch(problem);
