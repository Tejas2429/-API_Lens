"use strict";
const byId = (id) => document.getElementById(id);
const results = byId("results");
const form = byId("search-form");
const submit = form.querySelector("[type=submit]");
const names = {keyword: "Keyword baseline", bm25: "BM25", semantic: "MiniLM + FAISS", hybrid: "Hybrid · RRF"};
const explain = {
  documented_match: "The documentation matched the task and operation.",
  weak_documentation_match: "The closest operation did not cover enough of your request.",
  intent_mismatch: "The catalog results did not match the operation you asked for.",
  no_compatible_operation: "No matching HTTP operation in the selected catalog.",
  no_candidates: "No candidates matched the search and filters.",
};
let pending;
function node(tag, content, className) {
  const x = document.createElement(tag);
  if (content) x.textContent = content;
  if (className) x.className = className;
  return x;
}
function sourceLink(url) {
  const a = node("a", "Official documentation ↗");
  a.href = url;
  a.target = "_blank";
  a.rel = "noopener noreferrer";
  return a;
}
async function metadata() {
  try {
    const res = await fetch("/api/health");
    if (!res.ok) throw new Error("API unavailable");
    const data = await res.json();
    byId("catalog").textContent = data.endpoints + " endpoints · " + data.services.length + " services";
    for (const service of data.services) byId("service").add(new Option(service, service));
    for (const name of data.modes) {
      if (name === "semantic" || name === "hybrid") byId("mode").add(new Option(names[name], name));
    }
  } catch {
    byId("catalog").textContent = "Catalog unavailable. Check the server logs.";
  }
}
form.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (pending) pending.abort();
  const request = new AbortController();
  pending = request;
  results.setAttribute("aria-busy", "true");
  submit.disabled = true;
  results.replaceChildren(node("p", "Searching the catalog…", "placeholder"));
  const filters = {query: byId("query").value, mode: byId("mode").value,
    verifier: byId("verifier").value, service: byId("service").value || null, auth: byId("auth").value || null, k: 5};
  try {
    const generate = byId("generate-answer").checked;
    if (generate) filters.consent_external = true;
    const res = await fetch(generate ? "/api/answer" : "/api/search", {
      method: "POST", headers: {"Content-Type": "application/json"},
      signal: request.signal, body: JSON.stringify(filters),
    });
    if (!res.ok) {
      const data = await res.json().catch(() => ({}));
      throw new Error(typeof data.detail === "string" ? data.detail : "Search failed. Check your question and try again.");
    }
    const data = await res.json();
    if (pending !== request) return;
    if (generate) {
      const panel = node("div", "", "answer");
      panel.append(node("h2", data.status === "generated" ? "AI answer" : "Not enough evidence"),
        node("p", data.answer));
      if (data.notice) panel.append(node("p", data.notice, "muted"));
      results.replaceChildren(panel);
      for (const source of data.sources) {
        const card = node("article", "", "card");
        card.append(node("h3", "[" + source.id + "] " + source.title),
          node("p", source.method + " " + source.path), node("p", source.excerpt), sourceLink(source.url));
        results.append(card);
      }
      return;
    }
    const top = data.recommendations[0];
    const lead = node("div", "", top ? "answer" : "answer empty");
    lead.append(node("h2", top ? "Answer from the catalog" : "Not enough evidence"),
      node("p", data.answer));
    if (top) lead.append(sourceLink(top.url));
    if (data.verifier === "evidence") {
      const detail = node("details", "", "evidence");
      detail.append(node("summary", top ? "Why this endpoint?" : "Why it didn’t answer"));
      const e = data.evidence;
      detail.append(node("p", explain[e.reason] || "Evidence check applied."));
      if (e.operation) detail.append(node("p", "Detected operation: " + e.operation, "muted"));
      if (e.matched.length) detail.append(node("p", "Documented terms: " + e.matched.join(", "), "muted"));
      if (e.unmatched.length) detail.append(node("p", "Terms not matched: " + e.unmatched.join(", "), "muted"));
      lead.append(detail);
    } else {
      lead.append(node("p", "Original v1 checks. Use this mode to compare behavior, not as a verified recommendation.", "muted"));
    }
    lead.append(node("div", names[data.mode] + " · " + data.retrieval_ms + " ms retrieval", "meta"));
    results.replaceChildren(lead);
    for (const item of data.recommendations) {
      const card = node("article", "", "card");
      const head = node("div", "", "cardhead");
      head.append(node("h3", item.title), node("span", item.service + " · " + item.category, "badge"));
      const route = node("div", "", "route");
      route.append(node("code", item.method + " ", "method"), node("code", item.path));
      card.append(head, route, node("p", item.answer),
        node("p", "Auth: " + item.auth + " · Ranking score: " + item.score +
          (item.matches.length ? " · Matching terms: " + item.matches.join(", ") : ""), "muted"),
        sourceLink(item.url));
      if (item.workbench_id) {
        const target = node("a", "Inspect and draft →");
        target.href = "/workbench?operation=" + encodeURIComponent(item.workbench_id);
        card.append(document.createTextNode(" · "),target);
      }
      results.append(card);
    }
  } catch (error) {
    if (request.signal.aborted) return;
    const box = node("div", "", "answer empty");
    box.append(node("h2", "Could not search"), node("p", error.message));
    results.replaceChildren(box);
  } finally {
    if (pending === request) {
      pending = null;
      submit.disabled = false;
      results.setAttribute("aria-busy", "false");
    }
  }
});
for (const button of document.querySelectorAll("[data-query]")) {
  button.addEventListener("click", () => {
    byId("query").value = button.dataset.query;
    byId("service").value = "";
    byId("auth").value = "";
    form.requestSubmit();
  });
}
metadata();
