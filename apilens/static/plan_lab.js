"use strict";
const byId = id => document.getElementById(id);
const node = (tag, content, cls) => {
  const el = document.createElement(tag);
  if (content !== undefined) el.textContent = content;
  if (cls) el.className = cls;
  return el;
};
const link = (url, label) => {
  const el = node("a", label);
  el.href = url;
  el.target = "_blank";
  el.rel = "noopener noreferrer";
  return el;
};
const form = byId("fit-form"), fitStatus = byId("fit-status"), labStatus = byId("lab-status");
let entries = [], liveEnabled = false, fitRevision = 0, labRevision = 0;
const flags = ["permanent_free","commercial","no_key","no_billing","offline"];
const quantities = ["forecast_days","per_day","per_month"];
const val = key => form.elements.namedItem(key);
const clear = el => el.replaceChildren();
const appendAll = (el, children) => { el.replaceChildren(...children); };
const labels = {fits:"Fits", unverified:"Unverified", does_not_fit:"Doesn’t fit"};

async function api(path, body) {
  const r = await fetch(path, body === undefined ? undefined :
    {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(body)});
  const data = await r.json();
  if (!r.ok && !(r.status === 429 && data.mode === "mock")) {
    throw Error(typeof data.detail === "string" ? data.detail : "Check the form and try again.");
  }
  return {data, status:r.status};
}
function toggleFields() {
  const forecast = val("task").value === "forecast";
  const map = val("task").value === "map";
  byId("days-field").hidden = !forecast;
  byId("offline-field").hidden = !map;
  val("forecast_days").disabled = !forecast;
  val("offline").disabled = !map;
}
function readBrief() {
  const brief = {task:val("task").value, environment:val("environment").value};
  for (const key of flags) brief[key] = !val(key).disabled && val(key).checked;
  for (const key of quantities) if (!val(key).disabled && val(key).value) brief[key] = Number(val(key).value);
  return brief;
}
async function check() {
  const stamp = ++fitRevision;
  const out = byId("fit-rows");
  clear(out);
  fitStatus.textContent = "Checking requirements…";
  try {
    const {data} = await api("/api/plan-lab/fit", readBrief());
    if (stamp !== fitRevision) return;
    fitStatus.textContent = data.message;
    appendAll(out, data.results.map(row => {
      const card = node("article", undefined, "lab-card");
      card.append(node("span",labels[row.verdict],"verdict " + row.verdict),
        node("h3", row.provider + " · " + row.title), node("p",row.path,"lab-path"),
        node("p", row.plan + " · Terms checked " + row.checked),
        link(row.terms,"Official terms"));
      const checks = node("ul");
      row.checks.forEach(c => {
        const item = node("li", c.criterion + ": " + c.detail + " ");
        item.append(link(c.source,"Source"));
        checks.append(item);
      });
      if (row.checks.length) card.append(checks);
      const actions = node("div",undefined,"lab-bar");
      const open = node("button", "Open lab example", "quiet");
      open.type = "button";
      open.onclick = () => {byId("example").value = row.id; setExample(); byId("lab-title").focus();};
      actions.append(open);
      if (row.relaxation) {
        const edit = row.relaxation;
        const btn = node("button", edit.label,"quiet");
        btn.type = "button";
        btn.onclick = async () => {
          if (typeof edit.value === "boolean") val(edit.field).checked = edit.value;
          else val(edit.field).value = edit.value;
          await check();
          fitStatus.tabIndex = -1;
          fitStatus.focus();
        };
        actions.append(btn);
      }
      card.append(actions);
      return card;
    }));
  } catch (e) {
    if (stamp === fitRevision) fitStatus.textContent = e.message;
  }
}
const presets = {
  weather:{task:"forecast",forecast_days:7,commercial:true,environment:"production"},
  maps:{task:"map",offline:true,environment:"production"},
  upi:{task:"upi",environment:"production"},
};
function usePreset(key) {
  form.reset();
  Object.entries(presets[key]).forEach(([name,value]) => {
    if (typeof value === "boolean") val(name).checked = value;
    else val(name).value = value;
  });
  toggleFields();
  check();
}
const endpoint = () => entries.find(x => x.id === byId("example").value);
const mockPath = row => "/api/plan-lab/examples/" + encodeURIComponent(row.id) + "/mock?scenario=" + byId("scenario").value;
const quote = JSON.stringify;
function recipe(row) {
  const coords = "latitude=12.97&longitude=77.59";
  if (row.id === "om-current" || row.id === "om-forecast") {
    const params = row.id === "om-current" ? "current=temperature_2m" : "daily=temperature_2m_max&forecast_days=3";
    return {url:"https://api.open-meteo.com/v1/forecast?" + coords + "&" + params + "&timezone=Asia%2FKolkata"};
  }
  if (row.id === "wa-current" || row.id === "wa-forecast") {
    return {url:"https://api.weatherapi.com/v1/" + (row.id === "wa-current" ? "current.json?q=Bengaluru" : "forecast.json?q=Bengaluru&days=3"), key:true};
  }
  return null;
}
function snippet() {
  const row = endpoint();
  if (!row) return;
  const opt = byId("target").querySelector('option[value="provider"]');
  const provider = recipe(row);
  opt.disabled = !provider;
  if (!provider) byId("target").value = "mock";
  const request = byId("target").value === "provider" ? provider :
    {url:new URL(mockPath(row), location.origin).href};
  const url = quote(request.url);
  const lang = byId("language").value;
  let code;
  if (lang === "python") {
    code = [request.key ? "import os" : "", "from urllib.request import urlopen",
      request.key ? "from urllib.parse import urlencode" : "", "", "url = " + url,
      request.key ? 'url += "&" + urlencode({"key": os.environ["WEATHERAPI_KEY"]})' : "",
      "with urlopen(url, timeout=8) as response:", '    print(response.read().decode("utf-8"))'].join("\n").trim();
  } else if (lang === "javascript") {
    code = ["// Save as request.mjs and run with Node.js 18+.", "const url = new URL(" + url + ");",
      request.key ? 'if (!process.env.WEATHERAPI_KEY) throw Error("Set WEATHERAPI_KEY first.");\nurl.searchParams.set("key", process.env.WEATHERAPI_KEY);' : "",
      "const response = await fetch(url, {signal: AbortSignal.timeout(8000)});",
      'console.log(response.status, await response.json());'].join("\n");
  } else {
    code = request.key ? '# Bash: export WEATHERAPI_KEY first.\ncurl --max-time 8 -G --data-urlencode "key=$WEATHERAPI_KEY" ' + url :
      "curl --max-time 8 -i " + url;
  }
  byId("sample-code").textContent = code;
}
function syncLive() {
  const checkbox = byId("live-consent");
  byId("run-live").disabled = !checkbox.checked;
}
function setExample() {
  const row = endpoint();
  if (!row) return;
  ++labRevision;
  byId("run-mock").disabled = false;
  byId("example-note").textContent = row.setup;
  appendAll(byId("example-links"),[link(row.documentation,"Official documentation"),
    link(row.terms,"Plan terms"), node("span","Terms checked " + row.checked,"muted")]);
  byId("request-line").textContent = row.path;
  const scenario = byId("scenario");
  scenario.querySelector('option[value="trial"]').disabled = row.id !== "wa-forecast";
  scenario.value = "success";
  byId("target").value = "mock";
  byId("live-consent").checked = false;
  const live = liveEnabled && row.live_supported;
  byId("live-consent-label").hidden = !live;
  byId("run-live").hidden = !live;
  syncLive();
  byId("mock-response").textContent = "Run a mock to see a sample response.";
  clear(byId("fields"));
  labStatus.textContent = "";
  snippet();
}
async function run(mode) {
  const row = endpoint();
  if (!row) return;
  if (mode === "live" && !byId("live-consent").checked) return;
  const stamp = ++labRevision;
  const live = mode === "live";
  const buttons = [byId("run-mock"),byId("run-live")];
  buttons.forEach(btn => btn.disabled = true);
  clear(byId("fields"));
  byId("mock-response").textContent = "Waiting for response…";
  labStatus.textContent = live ? "Contacting Open-Meteo…" : "Running local fixture…";
  try {
    const {data,status} = await api(live ? "/api/plan-lab/examples/" + row.id + "/live" : mockPath(row),
      live ? {confirm:true} : undefined);
    if (stamp !== labRevision) return;
    byId("mock-response").textContent = JSON.stringify(data.payload ?? data, null, 2);
    labStatus.textContent = (live ? "Live request · " + data.checked_at + " · not a plan check" :
      "Simulated response · no provider contacted") + " · HTTP " + status;
    if (data.credential_context) byId("fields").append(node("li", data.note));
    if (status === 429) byId("fields").append(node("li", "Retry-After: wait 30 seconds in this sample."));
    else for (const [field,note] of Object.entries(row.fields)) byId("fields").append(node("li",field + " — " + note));
  } catch(e) {
    if (stamp === labRevision) {
      labStatus.textContent = e.message;
      byId("mock-response").textContent = "No response to display.";
    }
  } finally {
    if (stamp === labRevision) {
      byId("run-mock").disabled = false;
      if (live) byId("live-consent").checked = false;
      syncLive();
    }
  }
}
form.onsubmit = event => {event.preventDefault(); check();};
form.addEventListener("input", () => {
  ++fitRevision; clear(byId("fit-rows")); fitStatus.textContent = "Requirements changed. Check again.";
});
val("task").onchange = toggleFields;
document.querySelectorAll("[data-preset]").forEach(btn => btn.onclick = () => usePreset(btn.dataset.preset));
byId("example").onchange = setExample;
for (const id of ["scenario","language","target"]) byId(id).onchange = snippet;
byId("live-consent").onchange = syncLive;
byId("run-mock").onclick = () => run("mock");
byId("run-live").onclick = () => run("live");
byId("copy-code").onclick = async () => {
  try {
    await navigator.clipboard.writeText(byId("sample-code").textContent);
    labStatus.textContent = "Starter code copied.";
  } catch {
    labStatus.textContent = "Clipboard unavailable. Select and copy the code.";
  }
};
(async function init() {
  try {
    const {data} = await api("/api/plan-lab");
    entries = data.examples;
    liveEnabled = data.live_enabled;
    val("task").replaceChildren(...Object.entries(data.tasks).map(([id, label]) => new Option(label,id)));
    const groups = new Map();
    for (const row of entries) {
      if (!groups.has(row.domain)) {
        const group = node("optgroup");
        group.label = row.domain;
        groups.set(row.domain,group);
      }
      groups.get(row.domain).append(new Option(row.provider + " · " + row.title,row.id));
    }
    byId("example").replaceChildren(...groups.values());
    toggleFields();
    setExample();
  } catch (e) {fitStatus.textContent = "Couldn’t load the lab. Refresh to retry.";}
})();
