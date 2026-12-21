import { sourceForm, sourceJson, sourceManager } from "./planner.js";
import { saved } from "./navigation.js";

const views = {
  all: "All resources", syllabus: "Syllabus", books: "Textbooks", "previous-papers": "Previous papers",
  "answer-keys": "Official answer keys", "practice-papers": "Practice sets", "practice-answers": "Practice answers",
  "marking-schemes": "Marking schemes", visual: "Visual assets", missing: "Missing sources",
  review: "Needs review", history: "Fetch history",
};
const labels = {
  exam: "Examination", level: "Class or level", stage: "Stage", paper: "Paper", subject: "Subject",
  medium: "Medium", exam_year: "Exam year", academic_year: "Academic year", set_id: "Set",
  resource_type: "Resource type", source_authority: "Source authority", ingestion_method: "Ingestion method",
  verification_status: "Verification", classification_status: "Classification", indexing_status: "Indexing",
};
const kindName = k => views[k] || String(k || "").replaceAll("-", " ");
const pretty = value => String(value || "").replaceAll("_", " ");
const unique = values => [...new Set(values.filter(Boolean))].join(" · ");
function node(tag, text, cls) {
  const n = document.createElement(tag);
  if (text != null) n.textContent = text;
  if (cls) n.className = cls;
  return n;
}
function button(label, action, cls = "btn") {
  const b = node("button", label, cls);
  b.type = "button";
  b.onclick = action;
  return b;
}
function select(name, choices, selected, change) {
  const field = node("select", null, "select");
  field.setAttribute("aria-label", name);
  for (const [key, label] of choices) {
    const option = node("option", label);
    option.value = key;
    field.append(option);
  }
  field.value = selected;
  field.onchange = () => change(field.value);
  return field;
}

function preview(row, assets) {
  const modal = node("dialog", null, "library-preview");
  modal.setAttribute("aria-label", row.name);
  const bar = node("div", null, "lib-bar");
  const image = node("img");
  const caption = node("strong");
  const msg = node("p");
  let pos = 1;
  const previous = button("Previous", () => show(pos - 1));
  const next = button("Next", () => show(pos + 1));
  function show(index) {
    pos = index;
    caption.textContent = (assets ? "Asset " : "Page ") + pos + (assets ? " of " + row.visuals : "");
    previous.disabled = pos <= 1;
    next.disabled = assets && pos >= row.visuals;
    image.alt = caption.textContent + " · " + row.name;
    msg.textContent = "Loading preview…";
    image.hidden = true;
    image.onload = () => { image.hidden = false; msg.textContent = ""; };
    image.onerror = () => { msg.textContent = "No preview here. Check the page number or refresh the library."; next.disabled = true; };
    image.src = "/api/library/preview?" + new URLSearchParams({id:row.id,[assets ? "asset" : "page"]:pos});
  }
  bar.append(previous, caption, next, button("Close", () => modal.close()));
  modal.append(bar, node("h3", row.name), msg, image);
  if (assets) modal.append(node("p", "Candidate only. Check the crop and reuse terms before use."));
  modal.onclose = () => modal.remove();
  document.body.append(modal);
  modal.showModal();
  show(1);
}

function resource(row, reload) {
  const item = node("article", null, "lib-item");
  const info = node("div", null, "lib-info");
  const badge = node("span", row.kind === "fetch" ? "RUN" : row.status === "gap" ? "GAP" : "PDF", "lib-format");
  const scope = key => unique(row.scopes.map(s => s[key]));
  info.append(node("strong", row.name), node("small", unique([kindName(row.kind), scope("exam"), scope("level"),
    scope("paper"), scope("subject"), scope("medium"), scope("exam_year"), scope("set_id") && "Set " + scope("set_id"), row.version])));
  const actions = node("div", null, "lib-bar");
  const status = node("span", pretty(row.status), "lib-status");
  status.dataset.state = row.status;
  const channel = node("div", null, "lib-info");
  channel.append(node("span",unique(row.channels.map(c => pretty(c.ingestion_method)))),
    node("small", unique([row.pages && row.pages + " indexed pages", row.visuals && row.visuals + " visuals",
      row.review_pages && row.review_pages + " pages to review"])));
  const details = node("details", null, "lib-detail");
  details.append(node("summary","Location and metadata"),node("code","sources/" + row.path),node("small",row.id));
  for (const s of row.scopes) details.append(node("p",Object.entries(s).map(([k,v]) => labels[k] + " · " + v).join("   |   ")));
  for (const c of row.channels) details.append(node("p",unique([pretty(c.ingestion_method),pretty(c.source_authority)])));
  if (row.verification_status) details.append(node("p", "Verification · " + pretty(row.verification_status)
    + "   |   Classification · " + pretty(row.classification_status) + "   |   Indexing · " + pretty(row.indexing_status)));
  if (row.proposed) details.append(node("code","Proposed · " + row.proposed));
  if (row.created) details.append(node("small",row.created));
  if (row.kind === "fetch") {
    info.append(node("small", row.done + " of " + row.total + " items settled · " +
      Object.entries(row.counts).map(([k,v]) => v + " " + pretty(k)).join(" · ")));
    if (row.counts.failed) details.append(node("code","vlp sources fetch --resume " + row.id));
  }
  if (row.job) details.append(node("small", row.series + " · " + row.retries + " retries" + (row.batch ? " · batch " + row.batch : "")));
  if (row.error) info.append(node("small",pretty(row.error), "lib-error"));
  if (row.preview) actions.append(button("Preview", () => preview(row,false)));
  if (row.visuals) actions.append(button("Visuals ("+row.visuals+")", () => preview(row,true)));
  const feedback = node("p",null,"lib-note");
  feedback.setAttribute("role","status");
  async function submit(b, fn) {
    b.disabled = true;
    try { await fn(); await reload(); }
    catch (e) { feedback.textContent = e.message || "Action failed."; }
    finally { b.disabled = false; }
  }
  if (row.job && ["failed","uploaded"].includes(row.status)) {
    const retry = row.status === "failed";
    const url = retry ? "/api/sources/process/" + encodeURIComponent(row.job) + "/retry" : "/api/sources/process";
    const file = button(retry ? "Retry" : "File PDF", () => submit(file, () => sourceForm(row.series,row.job,url,false,"eng")));
    actions.append(file);
  }
  if (row.editable) {
    const editor = node("form", null, "lib-editor");
    editor.hidden = true;
    const fields = {};
    for (const key of ["exam","level","kind","paper","subject","medium","year","set_id"]) {
      const label = node("label", labels[key] || (key === "kind" ? "Resource type" : "Exam year"));
      const input = node("input",null,"select");
      input.value = key === "kind" ? row.kind : row.scopes[0]?.[key === "year" ? "exam_year" : key] || "";
      fields[key] = input;
      label.append(input);
      editor.append(label);
    }
    const update = button("Update preview", () => submit(update, async () => {
      const overrides = Object.fromEntries(
        Object.entries(fields)
          .map(([k,v]) => [k === "level" ? "class" : k, v.value.trim()])
          .filter(([,v]) => v)
      );
      const result = await sourceJson("/api/sources/preview",{id:row.job,overrides});
      if (result.preview?.config_errors?.length) throw new Error(result.preview.config_errors.join(" · "));
    }));
    editor.onsubmit = e => {e.preventDefault(); update.click();};
    editor.append(update);
    actions.append(button("Reclassify", () => {editor.hidden = !editor.hidden; details.open = true;}));
    details.append(editor);
  }
  item.append(badge,info,channel,status,actions,details,feedback);
  return item;
}

export async function showLibrary(container, current = () => true) {
  const root = node("section",null,"resource-library");
  const header = node("div",null,"lib-bar");
  const summary = node("div",null,"lib-summary");
  const upload = node("div",null,"lib-upload");
  const tabs = node("div",null,"lib-tabs");
  const tools = node("div",null,"lib-bar");
  const filters = node("details",null,"lib-filters");
  const heading = node("summary","Filters");
  const fields = node("div",null,"lib-fields");
  filters.append(heading,fields);
  const message = node("p","Loading local resources…","lib-note");
  message.setAttribute("role","status");
  const rows = node("div",null,"lib-results");
  const pager = node("div",null,"lib-bar lib-pages");
  let revision=0, timer, debounce;
  let state = {view:"all",page:1,size:20,sort:"name",q:""};
  const update = changes => {state={...state,page:1,...changes}; return load();};
  const search = node("input",null,"select");
  search.type = "search";
  search.placeholder = "Search files, subjects or source IDs";
  search.setAttribute("aria-label","Search resources");
  search.oninput = () => {clearTimeout(debounce); debounce=setTimeout(() => update({q:search.value}),220);};
  const sort = select("Sort resources", [["name","Name A–Z"],["newest","Newest first"],["status","Status"],["kind","Type"]],
    "name", sort => update({sort}));
  tools.append(search,sort,button("Clear filters", () => {
    clearTimeout(debounce); search.value=""; sort.value="name";
    state={view:state.view,page:1,size:state.size,q:"",sort:"name"}; void load();
  }));
  const add = button("Add PDF", () => {
    upload.hidden = !upload.hidden;
    if (!upload.hidden) upload.querySelector("select")?.focus();
  },"btn lib-primary");
  upload.hidden = true;
  add.disabled=true;
  header.append(node("h2","Resource overview"),button("Refresh",()=>load()),add);
  for (const [key,title] of Object.entries(views)) {
    const tab = button(title,()=>update({view:key,sort:key==="history"?"newest":sort.value}),"lib-tab");
    tab.dataset.viewKey=key;
    tabs.append(tab);
  }
  root.append(header,summary,upload,tabs,tools,filters,message,rows,pager);
  container.replaceChildren(root);
  async function load() {
    if (!current() || !root.isConnected) return;
    const seq=++revision;
    clearTimeout(timer);
    root.setAttribute("aria-busy","true");
    for (const tab of tabs.children) tab.setAttribute("aria-pressed",String(tab.dataset.viewKey===state.view));
    sort.value=state.sort;
    try {
      const response=await fetch("/api/library?"+new URLSearchParams(state));
      if (!response.ok) throw new Error("The library could not be read. Refresh to retry.");
      const data=await response.json();
      if (seq!==revision || !current() || !root.isConnected) return;
      state.page=data.page;
      if (!upload.children.length && data.series.length) {
        add.disabled=false;
        const host=node("div");
        const change=key=>{
          const manager=sourceManager(key,()=>{if (!upload.hidden) void load();});
          manager.open=true;
          host.replaceChildren(manager);
        };
        const chosen=data.series.includes(saved("planner-series")) ? saved("planner-series") : data.series[0];
        const series=select("Upload series",data.series.map(k=>[k,k]),chosen,change);
        const label=node("label","Upload series ");
        label.append(series); upload.append(label,host);
        add.onclick=()=>{upload.hidden=!upload.hidden; if (!host.children.length) change(series.value);};
      }
      summary.replaceChildren();
      for (const [label,n] of [["Known resources",data.known],["Indexed and ready",data.ready],
                              ["Missing files & gaps",data.missing],["Failed resources",data.failed]]) {
        const card=node("div");
        card.append(node("strong",n),node("span",label)); summary.append(card);
      }
      const active = Object.keys(labels).filter(key=>state[key]);
      heading.textContent="Filters" + (active.length ? " · "+active.length+" applied" : "");
      if (!fields.contains(document.activeElement)) {
        fields.replaceChildren();
        for (const [key,title] of Object.entries(labels)) {
          const label=node("label",title);
          const options=[...new Set([...(data.facets[key]||[]),state[key]].filter(Boolean))];
          label.append(select(title,[["","Any"],...options.map(v=>[v,pretty(v)])],state[key]||"",value=>update({[key]:value})));
          fields.append(label);
        }
      }
      const progress = data.runs.map(run=>"Fetch "+run.id+" · "+run.done+"/"+run.total+" settled");
      for (const key of ["queued","processing","uploaded"]) if (data.uploads[key]) progress.push(data.uploads[key]+" "+key);
      const note = state.view==="missing" ? "Missing local PDFs and unresolved targets from saved Fetch runs. Total expected coverage is unknown."
        : state.view==="visual" ? "Extracted figures and images are candidates for human review."
        : "Ready means indexed for local search. Answer and reuse checks are separate.";
      message.textContent=[data.total+" results",...progress,note].join("  ·  ");
      rows.replaceChildren(...data.items.map(row=>resource(row,load)));
      if (!data.items.length) rows.append(node("p", state.view==="missing" ? "No recorded gaps match this view." :
        "No matching resources. Try another view or clear the filters.", "lib-empty"));
      const prev=button("Previous",()=>update({page:data.page-1}));
      const next=button("Next",()=>update({page:data.page+1}));
      prev.disabled=data.page<=1; next.disabled=data.page*data.size>=data.total;
      pager.replaceChildren(select("Results per page",[10,20,50,100].map(n=>[String(n),n+" per page"]),String(data.size),
        size=>update({size})),prev,node("span","Page "+data.page+" of "+Math.max(1,Math.ceil(data.total/data.size))),next);
      if (data.active) timer=setTimeout(load,4000);
    } catch (e) {
      if (seq===revision) {message.textContent=e.message; rows.replaceChildren(); pager.replaceChildren();}
    } finally { if (seq===revision) root.removeAttribute("aria-busy"); }
  }
  await load();
}
