"use strict";
const $ = id => document.getElementById(id);
function node(tag,text="",cls="") {
  const x=document.createElement(tag);
  x.textContent=text;
  if(cls)x.className=cls;
  return x;
}
function anchor(text,url) {
  const el=node("a",text);
  el.href=url;
  el.target="_blank";
  el.rel="noopener noreferrer";
  return el;
}
function button(text,fn) {
  const b=node("button",text);
  b.type="button";
  b.addEventListener("click",fn);
  return b;
}
async function api(url,body) {
  const resp=await fetch(url,body===undefined?undefined:{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});
  const data=await resp.json();
  if(!resp.ok)throw new Error(typeof data.detail==="string"?data.detail:"Check the fields and try again.");
  return data;
}
const labels={
  none:"No API key",key:"API key required",oauth:"OAuth required",signed:"Signed requests",
  no:"No billing setup",required:"Billing required",check:"Check provider terms",
  allowed:"Permitted under provider terms",noncommercial:"Non-commercial only",
};
const accessLabels={public:"Public API",free_tier:"Free hosted tier",sandbox:"Sandbox only",self_hosted:"Self-hosted",production:"Hosted production"};
const factors={task:"Task fit",friction:"Setup ease",cost:"Cost / access",rights:"Usage rights",docs:"Documentation"};
const blendFactors={document_similarity:"Document similarity · 60%",query_match:"Query matching · 30%",decision_rank:"Decision rank · 10%"};
const selection=new Map();
let categories=[], criteria=[], weightsEdited=false, searchSeq=0, guideSeq=0;
function selectCategory(id) {
  if (![...$("category").options].some(o=>o.value===id))return;
  $("category").value=id;
  $("need").value="";
  renderCategories();
  find(null,true);
}
function renderCategories(){
  const query=$("category-query").value.toLowerCase().trim();
  const chosen=categories.filter(c=>[c.name,c.id,...(c.keywords||[])].join(" ").toLowerCase().includes(query));
  $("category-tiles").replaceChildren(...chosen.map(c=>{
    const b=button(c.name,()=>selectCategory(c.id));
    b.setAttribute("aria-pressed",String(c.id===$("category").value));
    b.append(node("small",String(c.count)));
    return b;
  }));
  $("category-status").textContent=chosen.length ? chosen.length+" of "+categories.length+" categories" : "No categories match that filter.";
}
async function loadCatalog() {
  try{
    const data=await api("/api/providers/catalog");
    categories=data.categories;
    criteria=data.criteria;
    $("category-count").textContent=String(categories.length);
    $("provider-count").textContent=String(data.total_providers);
    for(const c of categories){
      const o=node("option",c.name);o.value=c.id;$("category").append(o);
    }
    renderCategories();
    renderWeights();
  }catch(e){ $("category-status").textContent="Category catalog unavailable: "+e.message; }
}
function renderWeights(){
  const total=criteria.reduce((n,c)=>n+Number(c.weight||0),0);
  $("ranking-weights").replaceChildren(...criteria.map(c=>{
    const label=node("label",c.label);
    const field=node("input");
    field.type="number";field.min="0";field.max="100";field.step="any";field.dataset.factor=c.id;
    field.value=total<=1.01 ? Math.round(Number(c.weight)*1000)/10 : c.weight;
    field.addEventListener("input",()=>{weightsEdited=true;});
    label.append(field);
    return label;
  }));
}
function scoreText(score){
  return typeof score==="number"&&Number.isFinite(score) ? Math.round(score)+"/100" : "—";
}
function factorDetails(card){
  const details=node("details","","lens-details");
  details.append(node("summary","Why this ranking?"),node("p",(card.reasons||[]).join(" "), "muted"));
  const appendScores=(scores, labels)=>{
  const items=node("ul","","factor-list");
  for(const [id,raw] of Object.entries(scores||{})){
    const value=typeof raw==="object"&&raw!==null ? (raw.value??raw.score) : raw;
    if(typeof value!=="number"||!Number.isFinite(value))continue;
    const meter=node("meter");
    meter.max=100;meter.value=value;
    const li=node("li");
    meter.setAttribute("aria-label",labels[id]||id);
    li.append(node("span",labels[id]||id),meter,node("small",String(Math.round(value/(meter.max||1)*100))+"%"));
    items.append(li);
  }
  if(items.childElementCount)details.append(items);
  };
  if(card.blend){
    details.append(node("p","Report blend score components","muted"));
    appendScores(card.blend,blendFactors);
    details.append(node("p","Decision rank factors","muted"));
  }
  appendScores(card.factors,factors);
  return details;
}
function providerCard(c,idx){
  const card=node("article","","provider-card");
  const head=node("div","","card-head");
  head.append(node("span",(idx+1)+". "+(c.category_name||c.category),"badge"),node("strong",scoreText(c.score)));
  card.append(head,node("h3",c.name),node("span",accessLabels[c.access]||"Access terms","badge "+(c.access||"")),node("p",c.plan),node("p",c.limit,"muted"));
  const facets=node("dl","","plan-grid");
  for(const [name,value] of [["Access",labels[c.auth]],["Billing",labels[c.billing]],["Commercial",labels[c.commercial]],["You enter",(c.inputs||[]).join(", ")||"See guide"]]) {
    const row=node("div");row.append(node("dt",name),node("dd",value||"Check documentation"));facets.append(row);
  }
  card.append(facets,node("p",c.tradeoff,"muted"),factorDetails(c));
  const links=node("div","","api-links");
  links.append(anchor("Official plan ↗",c.pricing),anchor("API docs ↗",c.docs));
  const actions=node("div","","card-actions");
  const select=button(selection.has(c.id)?"Selected ✓":"Add to compare",()=>{
    if(selection.has(c.id))selection.delete(c.id);
    else if(selection.size>=3){
      $("compare-status").textContent="Select at most three. Remove one before adding another.";
      return;
    } else selection.set(c.id,c);
    select.textContent=selection.has(c.id)?"Selected ✓":"Add to compare";
    select.setAttribute("aria-pressed",String(selection.has(c.id)));
    renderCompare();
  });
  select.dataset.compare=c.id;select.setAttribute("aria-pressed",String(selection.has(c.id)));
  actions.append(button("Open beginner guide",()=>openGuide(c)),select);
  card.append(links,node("p",c.checked?"Checked "+c.checked:"Source-linked plan","muted"),actions);
  return card;
}
function clearCompare(){
  selection.clear();
  for(const b of document.querySelectorAll("[data-compare]")){b.textContent="Add to compare";b.setAttribute("aria-pressed","false");}
  renderCompare();
}
function renderCompare(){
  const rows=[...selection.values()];
  $("compare-panel").hidden=!rows.length;
  $("compare-status").textContent=rows.length===1?"Add another provider to compare.":"Comparing "+rows.length+" selected providers.";
  const table=node("table"), head=node("thead"), hr=node("tr");
  hr.append(node("th","Criterion"));
  for(const c of rows){const th=node("th",c.name);th.scope="col";hr.append(th);}
  head.append(hr);table.append(head);
  const body=node("tbody");
  for(const [name,fn] of [
    ["Score",c=>scoreText(c.score)],["Access",c=>accessLabels[c.access]||"Check"],
    ["Allowance",c=>c.limit],["Authentication",c=>labels[c.auth]],["Billing",c=>labels[c.billing]],["Terms",c=>c.tradeoff],
  ]){
    const row=node("tr"), th=node("th",name);th.scope="row";row.append(th);
    for(const c of rows)row.append(node("td",fn(c)||"Check provider terms"));
    body.append(row);
  }
  table.append(body);$("compare-table").replaceChildren(table);
}
async function find(event, jump=false) {
  if(event)event.preventDefault();
  const run=++searchSeq;guideSeq++;
  $("beginner-guide").hidden=true;
  const result=$("provider-cards"), status=$("provider-status");
  status.textContent="Checking the local provider catalog…";
  result.replaceChildren();
  $("method-pill").hidden=true;
  const payload={query:$("need").value,category:$("category").value,access:$("access").value,ranking:$("ranking").value,
    no_key:$("no-key").checked,commercial:$("commercial").checked,no_billing:$("no-billing").checked};
  if(weightsEdited){
    const weights=Object.fromEntries([...$("ranking-weights").querySelectorAll("input")].map(f=>[f.dataset.factor,Number(f.value)]));
    const total=Object.values(weights).reduce((a,b)=>a+b,0);
    if(!total||!Object.values(weights).every(v=>Number.isFinite(v)&&v>=0&&v<=100)){
      status.textContent="Enter ranking weights between 0 and 100, with at least one above zero.";return;
    }
    payload.weights=Object.fromEntries(Object.entries(weights).map(([id,value])=>[id,value/total]));
  }
  try{
    const data=await api("/api/providers/recommend",payload);
    if(run!==searchSeq)return;
    if(data.status==="choose_category"){
      clearCompare();
      status.textContent="Your task matches more than one category. Choose which one to compare.";
      for(const choice of data.options)result.append(button(data.categories?.[choice]||categories.find(c=>c.id===choice)?.name||choice,()=>{
        $("category").value=choice;renderCategories();find(null,true);
      }));
      return;
    }
    status.textContent=data.cards.length ? data.cards.length+" APIs · "+(data.message||"Sorted by fit for your task.") : data.message;
    $("method-pill").textContent=payload.ranking==="report" ? "Report blend" : payload.ranking.toUpperCase();
    $("method-pill").hidden=!data.cards.length;
    const next=new Map(data.cards.map(c=>[c.id,c]));
    for(const id of selection.keys()){
      if(next.has(id))selection.set(id,next.get(id));else selection.delete(id);
    }
    renderCompare();
    result.append(...data.cards.map(providerCard));
    if(jump)$("providers-results").scrollIntoView({block:"start"});
  }catch(error){if(run===searchSeq){clearCompare();status.textContent=error.message;}}
}
async function openGuide(card){
  const run=++guideSeq;
  const section=$("beginner-guide");
  section.hidden=false;
  $("guide-heading").textContent=card.name+" beginner guide";
  $("guide-heading").focus();
  $("guide-body").replaceChildren(node("p","Loading starter…"));
  const route="/api/providers/"+encodeURIComponent(card.id)+"/guide";
  try {
    const params = new URLSearchParams();
    if(card.use)params.set("use",card.use);
    if(card.city_hint)params.set("city",card.city_hint);
    const g=await api(route+"?"+params);
    if(run!==guideSeq)return;
    const host=$("guide-body");
    host.replaceChildren(node("p",g.setup));
    if(g.geocoder)host.append(anchor("Find city coordinates using Open-Meteo ↗",g.geocoder));
    if(g.coordinate_note)host.append(node("p",g.coordinate_note,"muted"));
    if(g.mode==="documentation"||!g.python){
      host.append(node("p","This entry is a documentation-based starter. API Lens does not execute requests."));
      if(g.request_example){
        host.append(node("h3","Read-only request example"),node("pre",g.request_example));
      }
      const links=node("div","","api-links");
      links.append(anchor("Open official API docs ↗",card.docs),anchor("Check plan and limits ↗",card.pricing));
      host.append(links);
      if(g.read)host.append(node("p",g.read,"muted"));
      return;
    }
    const form=node("form");
    const fields=node("div","","guide-inputs");
    for(const field of g.fields){
      const label=node("label",field.label);
      const input=node("input");
      input.name=field.name; input.value=g.values[field.name]; input.maxLength=350; input.required=true;
      label.append(input,node("small",field.help,"muted"));
      fields.append(label);
    }
    const update=node("button","Update example","primary");
    update.type="submit";
    const message=node("p");
    message.id="guide-message";
    message.setAttribute("aria-live","polite");
    const output=node("div");
    output.id="guide-output";
    form.append(fields,update,message);
    form.addEventListener("submit",async e=>{
      e.preventDefault(); message.textContent="";
      try {
        const next=await api(route,{use:card.use,city:card.city_hint,values:Object.fromEntries(new FormData(form))});
        if(run===guideSeq)renderStarter(output,message,next);
      } catch(error) {
        if(run===guideSeq) {
          output.replaceChildren();
          message.textContent=error.message;
        }
      }
    });
    host.append(form,output);
    renderStarter(output,message,g);
  }catch(error){
    if(run===guideSeq)$("guide-body").replaceChildren(node("p",error.message));
  }
}
function renderStarter(out,message,g){
  out.replaceChildren(node("h3","1. Review the request","divider"),node("code",g.method+" "+g.endpoint));
  if(Object.keys(g.query).length)out.append(node("h4","Query parameters"),node("pre",JSON.stringify(g.query,null,2)));
  if(Object.keys(g.body).length)out.append(node("h4","JSON body"),node("pre",JSON.stringify(g.body,null,2)));
  if(g.credential_env)out.append(node("p","Set your provider key locally first. In Windows PowerShell, replace the placeholder in the line below. Never paste your actual key into API Lens or commit it to Git."),
    node("pre","$env:"+g.credential_env+' = "YOUR_KEY_HERE"'));
  if(g.url_example)out.append(anchor("Open this request on the provider site ↗",g.url_example),node("p","Opening this link sends the shown values to the provider. Only use data you’re comfortable sending.","muted"));
  out.append(node("h3","2. Run the Python example","divider"),node("p","Save as example.py and run python example.py. It uses the Python standard library."),node("pre",g.python));
  if(navigator.clipboard)out.append(button("Copy Python example",async ()=>{
    try{await navigator.clipboard.writeText(g.python);message.textContent="Python example copied.";}
    catch{message.textContent="Clipboard unavailable. Select and copy the code manually.";}
  }));
  out.append(node("h3","3. Read the response","divider"),node("p",g.sample_label+" "+g.read),node("pre",JSON.stringify(g.sample_response,null,2)));
}
$("recommend").addEventListener("submit",e=>find(e,true));
$("category-query").addEventListener("input",renderCategories);
$("category").addEventListener("change",renderCategories);
$("clear-compare").addEventListener("click",clearCompare);
$("reset-weights").addEventListener("click",()=>{weightsEdited=false;renderWeights();});
for(const chip of document.querySelectorAll("[data-q]"))chip.addEventListener("click",()=>{
  $("need").value=chip.dataset.q;
  $("category").value="auto";
  renderCategories();find(null,true);
});
for(const chip of document.querySelectorAll("[data-category]"))chip.addEventListener("click",()=>selectCategory(chip.dataset.category));
for(const key of ["access","ranking","no-key","commercial","no-billing"]){
  $(key).addEventListener("change",()=>{if($("need").value.trim()||$("category").value!=="auto")find();});
}
loadCatalog();
