"use strict";
const get = (id) => document.getElementById(id);
const n = (tag, value="", cls="") => {
  const node = document.createElement(tag);
  node.textContent = value;
  if (cls) node.className = cls;
  return node;
};
const link = (label, href) => {
  const a = n("a", label);
  a.href = href;
  a.target = "_blank";
  a.rel = "noopener noreferrer";
  return a;
};
const btn = (label, action) => {
  const b = n("button",label);
  b.type = "button";
  b.addEventListener("click",action);
  return b;
};
async function call(path, options) {
  const result = await fetch(path,options);
  const data = await result.json();
  if (!result.ok) throw new Error(typeof data.detail === "string" ? data.detail :
    "The local workbench could not complete that request. Check the input and try again.");
  return data;
}
const origin = "/api/workbench/operations";
let current = "", detailVersion = 0, lookupVersion = 0;

async function listOperations(event) {
  if (event) event.preventDefault();
  const index = ++lookupVersion;
  const count = get("operation-count");
  count.textContent = "Searching local snapshots…";
  const p = new URLSearchParams({q:get("operation-query").value.trim()});
  if (get("operation-service").value) p.set("service",get("operation-service").value);
  if (get("operation-method").value) p.set("method",get("operation-method").value);
  if (get("operation-auth").value) p.set("auth", get("operation-auth").value);
  p.set("include_deprecated", String(get("operation-deprecated").checked));
  try {
    const payload = await call(origin + "?" + p);
    if (index !== lookupVersion) return;
    const select = get("operation-service");
    if (select.options.length === 1) for (const name of payload.services) select.add(new Option(name,name));
    const controls = payload.operations.map(op => {
      const b = btn(op.title,() => inspect(op.id));
      b.dataset.operation = op.id;
      b.setAttribute("aria-pressed",String(op.id === current));
      b.append(n("small",op.method + " " + op.path + " · " + op.service));
      return b;
    });
    get("operations").replaceChildren(...controls);
    count.textContent = payload.total_matches ? "Showing " + controls.length + " of " + payload.total_matches +
      " matches · " + payload.total_catalog + " in the workbench" :
      "No matching operation. Try a shorter task or clear the filters.";
  } catch (error) {
    if (index === lookupVersion) count.textContent = error.message;
  }
}
function field(p, preset) {
  const label = n("label",p.name + " (" + p.location + ", " + p.type + (p.required ? ", required" : "") + ")");
  const choices = p.choices.length ? p.choices : (p.type === "boolean" ? ["true","false"] : []);
  const control = n(choices.length ? "select" : "input");
  if (choices.length) {
    control.add(new Option("Choose a value",""));
    for (const value of choices) control.add(new Option(String(value),String(value)));
  } else {
    control.type = "text";
    control.maxLength = p.max_length === null ? 300 : Math.min(300,p.max_length);
    if (p.type === "number" || p.type === "integer") control.inputMode = "decimal";
  }
  control.name = p.location + "." + p.name;
  control.autocomplete = "off";
  if (preset !== undefined) control.value = String(preset);
  label.append(control);
  if (p.description) label.append(n("small",p.description));
  return label;
}
const canEnter = (p) => p.scalar && !/apikey|accesstoken|clientsecret|password|securitytoken|^authorization$|^token$|^secret$/i.test(p.name.replace(/[^a-z0-9]/gi,""));
async function inspect(id, focused = false, prefill = {}) {
  current = id;
  const index = ++detailVersion;
  const container = get("operation-detail");
  for (const b of get("operations").querySelectorAll("button")) {
    b.setAttribute("aria-pressed",String(b.dataset.operation === id));
  }
  container.replaceChildren(n("p","Loading operation contract…","muted"));
  get("draft-result").replaceChildren();
  try {
    const op = await call(origin + "/" + encodeURIComponent(id));
    if (index !== detailVersion) return;
    const title = n("h3",op.title);
    title.tabIndex = "-1";
    container.replaceChildren(title,n("p",op.description),n("p",op.method + " " + op.path,"route"));
    container.append(n("div",op.service + " · Auth: " + op.authentication +
      (op.deprecated ? " · Deprecated" : ""),"badge"));
    const sources = n("p");
    sources.append(link("Official documentation ↗",op.docs_url),document.createTextNode(" · "),link("Source snapshot ↗",op.source.url));
    container.append(sources,n("p","Source version: " + op.source.version + " · Captured " + op.source.retrieved_on,"meta"));
    if (op.auth_schemes.length) container.append(n("p",op.auth_schemes.join(", "),"muted auth-note"));
    const params = n("details");
    params.append(n("summary","All documented parameters"));
    const rows = n("ul");
    for (const p of op.parameters) rows.append(n("li",p.name + " · " + p.location + " · " + p.type + (p.required ? " · required" : "") +
      (canEnter(p) ? "" : " · reference only")));
    if (!op.parameters.length) rows.append(n("li","No parameters in this source."));
    params.append(rows);
    container.append(params);
    if (op.issues.length || !["GET","HEAD"].includes(op.method) || op.request_body) {
      container.append(n("p",op.issues.length ? op.issues.join(". ") :
        "This operation is documented here but cannot be drafted. Use the official reference for writes or request bodies.","auth-note"));
      return;
    }
    const form = n("form");
    const required = n("div","","field-list");
    const optional = n("details");
    const extras = n("div","","field-list");
    optional.append(n("summary","Optional inputs"),extras);
    for (const p of op.parameters) {
      if (canEnter(p)) {
        const value = prefill[p.location + "." + p.name];
        if (!p.required && value !== undefined) optional.open = true;
        (p.required ? required : extras).append(field(p, value));
      }
    }
    form.append(required);
    if (extras.childElementCount) form.append(optional);
    const submit = n("button","Generate request draft","primary");
    submit.type = "submit";
    form.append(submit);
    form.addEventListener("submit",async e => {
      e.preventDefault();
      const result = get("draft-result");
      submit.disabled = true;
      result.replaceChildren(n("p","Building draft locally…"));
      try {
        const values = Object.fromEntries([...new FormData(form)].filter(([,value]) => value !== ""));
        const draft = await call(origin + "/" + encodeURIComponent(id) + "/draft",{
          method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({values}),
        });
        if (index === detailVersion) renderDraft(result,draft);
      } catch (error) {
        if (index === detailVersion) result.replaceChildren(n("p",error.message));
      } finally {
        submit.disabled = false;
      }
    });
    container.append(form);
    if (focused) title.focus();
  } catch (error) {
    if (index === detailVersion) container.replaceChildren(n("p",error.message));
  }
}
function renderDraft(out,draft) {
  out.replaceChildren(n("h3",draft.status === "draft" ? "Request draft" :
    draft.status === "incomplete" ? "Complete the required inputs" : "Draft unavailable"));
  for (const item of draft.missing) out.append(n("p","Missing: " + item));
  for (const item of draft.errors) out.append(n("p",item));
  for (const item of draft.notes) out.append(n("p",item,"muted"));
  if (draft.status !== "draft") return;
  out.append(n("h4","Windows PowerShell"),n("pre",draft.powershell),n("h4","cURL in Bash"),n("pre",draft.curl));
  const status = n("p","","muted");
  if (navigator.clipboard) {
    out.append(btn("Copy PowerShell",async () => {
      try {
        await navigator.clipboard.writeText(draft.powershell);
        status.textContent = "Copied.";
      } catch {
        status.textContent = "Clipboard unavailable. Select and copy the code manually.";
      }
    }),status);
  }
}
async function flowIndex() {
  const host = get("flows");
  try {
    const payload = await call("/api/workbench/workflows");
    if (!payload.workflows.length) {
      host.replaceChildren(n("p","No guided workflows apply to this snapshot.","muted"));
      return;
    }
    host.replaceChildren(...payload.workflows.map(flow => {
      const toggle = btn(flow.title,() => {
        for (const other of host.querySelectorAll("button")) other.setAttribute("aria-pressed","false");
        toggle.setAttribute("aria-pressed","true");
        const area = get("flow-detail");
        const list = n("ol");
        for (const step of flow.steps) {
          const line = n("li",step.instruction);
          line.append(n("div",step.handoff,"muted"),
            btn("Inspect " + step.method + " " + step.path,() => inspect(step.operation,true)),
            link("Docs ↗", step.docs_url));
          list.append(line);
        }
        area.hidden = false;
        area.replaceChildren(n("p",flow.summary),list, handoffPanel(flow));
      });
      toggle.setAttribute("aria-pressed","false");
      toggle.append(n("small",flow.provider));
      return toggle;
    }));
  } catch (error) {
    host.replaceChildren(n("p",error.message));
  }
}
get("lookup").addEventListener("submit",listOperations);
get("operation-service").addEventListener("change",listOperations);
get("operation-method").addEventListener("change",listOperations);
get("operation-auth").addEventListener("change",listOperations);
get("operation-deprecated").addEventListener("change",listOperations);
listOperations();
flowIndex();
const operationFromLink = new URLSearchParams(location.search).get("operation");
if (operationFromLink && /^[a-z0-9-]{1,111}$/.test(operationFromLink)) inspect(operationFromLink);

function handoffPanel(flow) {
  const box = n("details","","handoff");
  const status = n("div");
  status.setAttribute("aria-live","polite");
  const form = n("form");
  const inputs = n("div","","field-list");
  const payloadLabel = n("label","Step 1 response (JSON; remove private data and credentials)");
  const payload = n("textarea");
  payload.rows = 4;
  payload.maxLength = 100000;
  payloadLabel.append(payload);
  inputs.append(payloadLabel);
  let choice, owner, repo;
  if (flow.id !== "us-point-to-forecast") {
    const label = n("label","Result index (0 is first; required if several match)");
    choice = n("input");
    choice.type = "number";
    choice.min = "0";
    choice.max = "10000";
    choice.step = "1";
    label.append(choice);
    inputs.append(label);
  }
  if (flow.id === "repo-to-pr-files") {
    const ownerLabel = n("label","Repository owner");
    const repoLabel = n("label","Repository name");
    owner = n("input"); owner.maxLength = 150;
    repo = n("input"); repo.maxLength = 150;
    ownerLabel.append(owner); repoLabel.append(repo);
    inputs.append(ownerLabel, repoLabel);
  }
  const validate = n("button","Validate pasted JSON","primary");
  validate.type = "submit";
  async function preview(synthetic) {
    status.replaceChildren(n("p","Checking the handoff locally…"));
    if (!synthetic && !payload.value.trim()) {
      status.replaceChildren(n("p","Paste a Step 1 JSON response or use the synthetic sample."));
      return;
    }
    const input = {payload:synthetic ? null : payload.value};
    if (choice) {
      if (synthetic) input.selected = 0;
      else if (choice.value !== "") input.selected = Number(choice.value);
    }
    if (!synthetic && owner) input.context = {"path.owner":owner.value, "path.repo":repo.value};
    try {
      const result = await call("/api/workbench/workflows/" + encodeURIComponent(flow.id) + "/handoff", {
        method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(input),
      });
      const list = n("ul");
      for (const [key,val] of Object.entries(result.values)) list.append(n("li",key + ": " + val));
      status.replaceChildren(n("p",result.synthetic ? "Synthetic handoff validated." : "Handoff validated against the next operation."),
        list,btn("Open step 2 with these inputs",()=>inspect(result.operation,true,result.values)));
    } catch (error) {
      status.replaceChildren(n("p",error.message));
    }
  }
  form.addEventListener("submit",event=>{ event.preventDefault(); preview(false); });
  form.append(inputs,validate);
  box.append(n("summary","Validate a workflow handoff"),
    n("p","Use synthetic data to practice, or paste a response after removing information you don’t want processed locally.","muted"),
    btn("Use synthetic sample",()=>preview(true)),form,status);
  return box;
}

function showDiff(diff) {
  const result = get("comparison");
  result.replaceChildren(n("h3","Snapshot comparison"),
    n("p",diff.summary.potential_break + " potentially breaking · " +
      diff.summary.review + " review · " + diff.summary.additive + " additive","badge"),
    n("p",diff.scope,"muted"));
  const rows = n("ul","","diff-list");
  for (const change of diff.changes) {
    const line = n("li");
    const status = {potential_break:"Potential break",review:"Review",additive:"Additive"}[change.impact];
    const detail = n("strong",status + " · " + change.method + " " + change.path);
    line.append(detail,n("div",change.field + ": " + JSON.stringify(change.before) + " → " + JSON.stringify(change.after)),
      n("div",change.detail,"muted"));
    rows.append(line);
  }
  result.append(diff.changes.length ? rows : n("p","No differences in tracked fields."));
}
let diffVersion=0;
async function runDiff(event, useDemo) {
  if (event) event.preventDefault();
  const request=++diffVersion;
  const result=get("comparison");
  result.replaceChildren(n("p","Comparing snapshots locally…"));
  try {
    let data;
    if (useDemo) data = await call("/api/workbench/compare/demo");
    else {
      const before=get("snapshot-before").files[0], after=get("snapshot-after").files[0];
      if (!before || !after) throw new Error("Choose both snapshot JSON files first.");
      if (before.size + after.size > 1950000) throw new Error("The two files must total less than 1.95 MB.");
      let files;
      try { files = await Promise.all([before.text(),after.text()]).then(input=>input.map(text=>JSON.parse(text))); }
      catch { throw new Error("Choose valid JSON files exported by API Lens."); }
      data = await call("/api/workbench/compare",{
        method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({before:files[0],after:files[1]}),
      });
    }
    if (request === diffVersion) showDiff(data);
  } catch (error) {
    if (request === diffVersion) result.replaceChildren(n("p",error.message));
  }
}
get("demo-diff").addEventListener("click",event=>runDiff(event,true));
get("compare-snapshots").addEventListener("submit",event=>runDiff(event,false));
