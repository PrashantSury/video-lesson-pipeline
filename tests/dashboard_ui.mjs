// Optional offline DOM harness. See docs/dashboard/TESTING.md for setup.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { Window } from "../output/phase6-checks/node_modules/happy-dom/lib/index.js";
import { boardPage } from "../src/vlp/dashboard/static/js/board.js";
import { parseRoute } from "../src/vlp/dashboard/static/js/navigation.js";

const episodes = Array.from({length: 1200}, (_, i) => ({
  series: i % 2 ? "math" : "language", id: "ex" + Math.floor(i / 2),
  topic: i % 4 === 1 ? "Addition" : "Reading", language: "mr",
  preview: true, state: i % 3 ? "qa_passed" : "rendered", open_review: i % 3,
  display_status: i === 0 ? "Needs review" : undefined
}));
const prefs = {series:"math", query:"ADDIT", stage:"rendered", page:99, size:25, sort:"topic"};
const page = boardPage(episodes, prefs);
assert.equal(page.total, 100);
assert.equal(page.page, 4);
assert.deepEqual(page.items, episodes.filter(ep => ep.topic === "Addition" && ep.state === "rendered").slice(-25));
for (const invalid of ["#invalid", "#approval/../secret", "#quota/x", "#chunks/series", "#approval/a/b/c"]) {
  assert.deepEqual(parseRoute(invalid), {view:"board", key:""});
}
assert.deepEqual(parseRoute("#planner"), {view:"planner", key:""});
const ties = [
  {series:"zeta",id:"ex1",topic:"Same"},
  {series:"alpha",id:"ex2",topic:"Same"},
  {series:"alpha",id:"ex1",topic:"Same"}
];
assert.deepEqual(boardPage(ties,{query:"",series:"",stage:"",sort:"topic",desc:false,page:1,size:10}).items
  .map(ep=>ep.series+"/"+ep.id),["alpha/ex1","alpha/ex2","zeta/ex1"]);

const window = new Window({url:"http://127.0.0.1/ui/#board", settings:{
  disableJavaScriptFileLoading:true, disableCSSFileLoading:true, disableIframePageLoading:true,
  disableJavaScriptEvaluation:true
}});
const { document } = window;
for (const name of ["window","document","location","history","localStorage","Event","Image","Option"]) {
  globalThis[name] = window[name];
}
const scheduled = [];
const clearedTimers = [];
window.setTimeout = (callback, delay) => (scheduled.push({callback, delay}), scheduled.length);
window.clearTimeout = id => { clearedTimers.push(id); };
if (window.HTMLDialogElement) {
  window.HTMLDialogElement.prototype.showModal ??= function () { this.open = true; };
  window.HTMLDialogElement.prototype.close ??= function () { this.open = false; this.onclose?.(); };
}
class FakeNotification {
  static permission = "granted";
  static items = [];
  static async requestPermission() { return "granted"; }
  constructor(title, options) { FakeNotification.items.push({title, options}); }
}
Object.defineProperty(window, "Notification", {value: FakeNotification, configurable: true});
globalThis.Notification = FakeNotification;
window.localStorage.setItem("vlp.ui.notifications", "disabled");
globalThis.Option ??= function Option(label,value) {
  const element = document.createElement("option");
  element.textContent = label;
  element.value = String(value);
  return element;
};
document.body.innerHTML = readFileSync("src/vlp/dashboard/static/index.html","utf8")
  .split("<body>")[1].split("</body>")[0].split("<script")[0];
const csrf = document.createElement("meta");
csrf.name = "csrf-token";
csrf.content = "test-token";
document.head.append(csrf);
const $ = selector => document.querySelector(selector);
const $$ = selector => [...document.querySelectorAll(selector)];
const change = (selector, value, type = "change") => {
  const target = $(selector);
  target.value = value;
  target.dispatchEvent(new Event(type, {bubbles:true}));
};
const tick = () => new Promise(r => setTimeout(r, 10));
const key = key => document.body.dispatchEvent(new window.KeyboardEvent("keydown",{key,bubbles:true}));
let paused = 0;
window.HTMLMediaElement.prototype.pause = () => paused++;
window.HTMLMediaElement.prototype.load = () => {};
const paths = [];
const plannerChanges = [];
const generationChanges = [];
let generationJobs = [];
let failJobsRequest = false;
let publishEnabled = false;
let creationError = false;
let batchResponse = {status:404, data:{error:"That batch was not found."}};
let publishJobs = [];
const publishPosts = [];
const setupPosts = [];
const libraryRequests = [];
const libraryActions = [];
const v2EditorCalls = [];
let libraryItems = [
  {
    id:"combo123", name:"0101_4th_MarathiI-P-1_26_A.pdf", path:"msce-scholarship/class-4/paper-1/previous-papers/year-2026/medium-marathi/set-A/0101_4th_MarathiI-P-1_26_A.pdf",
    kind:"previous-papers", status:"ready", pages:12, review_pages:0, visuals:2, preview:true,
    verification_status:"verified", classification_status:"classified", indexing_status:"indexed",
    channels:[{ingestion_method:"fetch", source_authority:"exam_authority"}],
    scopes:[
      {exam:"msce-scholarship", level:"class-4", stage:"prelims", paper:"paper-1", subject:"marathi", medium:"marathi", exam_year:"2026", set_id:"A", resource_type:"previous-papers"},
      {exam:"msce-scholarship", level:"class-4", stage:"prelims", paper:"paper-1", subject:"maths", medium:"marathi", exam_year:"2026", set_id:"A", resource_type:"previous-papers"}
    ]
  },
  {
    id:"job-99", job:"9".repeat(32), series:"example", retries:1, batch:"b".repeat(32),
    name:"ambiguous.pdf", path:"inbox/dashboard/999/ambiguous.pdf",
    kind:"notes", status:"failed", error:"INDEX_FAILED", pages:1, review_pages:0, visuals:0, preview:true, editable:true,
    proposed:"msce-scholarship/class-4/paper-1/maths/notes/ambiguous.pdf",
    verification_status:"unverified", classification_status:"staged", indexing_status:"failed",
    channels:[{ingestion_method:"dashboard_upload", source_authority:"user_upload"}],
    scopes:[{exam:"msce-scholarship", level:"class-4", paper:"paper-1", subject:"maths", resource_type:"notes"}]
  }
];
let plannerData = {
  series:"example", series_options:["example"], revision:"r1", available_count:1, total_count:1,
  suggested_prefix:"ex", suggested_ids:Array.from({length:32}, (_,i)=>`ex${String(i+2).padStart(2,"0")}`),
  reserved_ids:["ex01"], source_readiness:"ready",
  rows:[{position:1,episode:"ex01",topic:"<img src=x onerror=alert(1)>",status:"Available",
    display_status:"Ready to render",source_readiness:"ready",next_action:"Render the lesson",
    run_id:null,can_move_up:false,can_move_down:false,can_move_draft:true,can_edit_topic:true,
    form:{title:"",hook:"",heading:"",points:[],question:"",options:[],answer:null,why:"",
      recap_heading:"",recap_points:[]}}],
  recent_runs:[]
};
let releaseBoard;
const firstBoard = new Promise(resolve => { releaseBoard = resolve; });
globalThis.fetch = async (url, options = {}) => {
  if (url.startsWith("/api/voices?")) return {ok:true, json:async()=>({
    selected:"mr-gemini-kore", presets:["Kore","Charon","Algieba","Orus","Fenrir","Sulafat"].map(name=>({
      id:"mr-gemini-"+name.toLowerCase(), label:"Gemini "+name, description:"Marathi"
    }))
  })};
  if (url.startsWith("/api/snapshot?view=board")) await firstBoard;
  paths.push(url);
  let data;
  let status = 200;
  if (url.startsWith("/api/episode-index?")) data = {episodes};
  else if (url === "/api/snapshot" || url.startsWith("/api/snapshot?view=board")) data = {episodes:episodes.slice(0, 360).map((ep,i)=>({...ep,preview:i%12===9}))};
  else if (url.startsWith("/api/qa/")) data = {checks:[], review:[], warnings:[], status:"missing", layout:"unknown"};
  else if (url.startsWith("/api/chunks/")) data = {slides:[0,17].map(start => ({
    start, duration:17, status:"cached", flags:[], title:"Slide "+start
  }))};
  else if (url === "/api/quota") data = {rows:[]};
  else if (url === "/api/health") data = [];
  else if (url.startsWith("/api/sources?")) data = {
    series:"example", rights_licence_no:"Sample rights", sources:[{
      id:"a".repeat(32), name:"paper.pdf", kind:"previous-papers", size:128, pages:2,
      status:"ready", indexed:true, path:"demo-exam/class-5/paper-1/reasoning/previous-papers/paper.pdf"
    }]
  };
  else if (url.startsWith("/api/jobs?")) {
    if (failJobsRequest) throw Error("synthetic polling failure");
    data = {jobs:generationJobs};
  }
  else if (url === "/api/generation" && options.method === "POST") {
    const form = new URLSearchParams(options.body);
    generationChanges.push(form);
    generationJobs = [{
      id:"generation-123", provider:form.get("provider"), action:form.get("action"),
      status:"completed", progress:100,
      results:JSON.parse(form.get("episodes")).map(episode => ({
        episode, status:"draft", path:`content/lessons/example/${episode}.json`
      }))
    }];
    data = {id:"generation-123",status:"queued"};
  }
  else if (url.startsWith("/api/publish/status?")) {
    if (!publishEnabled) {
      status = 403;
      data = {error:"Uploading is turned off on this dashboard.",
        enabled:false};
    } else data = {
      enabled:true, series:"example", channel:{handle:"@TestChannel",channel_id:null}, made_for_kids:false,
      privacy_options:["private","unlisted"], default_privacy:"unlisted", playlist:{title:"Example lessons",id:null},
      quota:{day:"2026-12-15",units_used:0,unit_limit:10000,inserts_used:0,insert_limit:100},
      rights_licence_no:"Sample rights", rights_reminder:"Textbook reuse terms are your responsibility.",
      active:false, jobs:publishJobs
    };
  }
  else if (url.startsWith("/api/publish/") && options.method === "POST") {
    const form = new URLSearchParams(options.body);
    publishPosts.push({url, form});
    if (url === "/api/publish/start") {
      if (form.get("confirmation") !== "UPLOAD 1 VIDEO") {
        status = 422;
        data = {error:"The confirmation must be exactly UPLOAD 1 VIDEO. Preview again."};
      } else data = {id:"b".repeat(32), status:"queued"};
    } else data = {
      series:"example", privacy:form.get("privacy") || "unlisted", channel:{handle:"@TestChannel",channel_id:null},
      made_for_kids:false, playlist:null, rights_licence_no:null, rights_reminder:"Textbook reuse terms are your responsibility.",
      quota:{day:"2026-12-15",units_used:0,unit_limit:10000,inserts_used:0,insert_limit:100,estimated_units:2108},
      eligible:[{episode:"ex01",title:"<img src=x onerror=alert(1)>",video_sha256:"a".repeat(64),bundle_sha256:"c".repeat(64)}],
      ineligible:[{episode:"ex02",title:null,reasons:["Preview-only (silent) render or unavailable voice provenance."]}],
      nonce:"nonce-1", confirmation_phrase:"UPLOAD 1 VIDEO", expires_in:300
    };
  }
  else if (url === "/api/setup/catalog") data = {
    languages:[{key:"mr",label:"Marathi"},{key:"en",label:"English"}],
    exams:[{key:"demo-exam",label:"Demo Scholarship",language:"mr",classes:[{key:"class-4",label:"Class 4",
      papers:[{key:"paper-1",label:"Paper 1",subjects:[
        {key:"marathi",label:"Marathi",books:[{label:"Balbharati Class 4 Marathi",found:true,files:["book.pdf"]}]},
        {key:"maths",label:"Maths",books:[{label:"Balbharati Class 4 Maths",found:false,files:[]}]}]}]}]}]
  };
  else if (url.startsWith("/api/setup/syllabus?")) data = {
    objectives:[{id:"ST-1-1",objective:"Numbers",already:true},
      {id:"ST-1-2",objective:"<b>Addition</b>",already:false}]
  };
  else if (url.startsWith("/api/setup/chapters?")) data = {
    problem:null, books:[], syllabus:{files:["syllabus.pdf"], missing:["<b>Grammar</b>"]},
    chapters:[{ref:"a".repeat(12)+"-1",number:1,title:"<img src=x onerror=alert(2)>",pages:"1–2",already:true,on_syllabus:true},
      {ref:"a".repeat(12)+"-3",number:3,title:"कौतुकाची थाप",pages:"8–13",already:false,on_syllabus:false}]
  };
  else if (url.startsWith("/api/setup/files?")) data = {
    problem:null, textbooks:[{label:"Balbharati Class 4 Marathi",found:true,files:["book.pdf"]}],
    exam_files:[{kind:"Syllabus",name:"syllabus.pdf"}]
  };
  else if (url === "/api/setup/series" && options.method === "POST") {
    setupPosts.push(new URLSearchParams(options.body));
    data = {series:"example", created:true, message:"Series example created."};
  }
  else if (url.startsWith("/api/library?")) {
    libraryRequests.push(url);
    const qp = new URLSearchParams(url.split("?")[1]);
    const subj = qp.get("subject") || "";
    const filtered = subj ? libraryItems.filter(it => it.scopes.some(s => s.subject === subj)) : libraryItems;
    data = {
      series:["example"], items:filtered, total:filtered.length, page:Number(qp.get("page") || 1),
      size:Number(qp.get("size") || 20),
      facets:{
        exam:["msce-scholarship"], level:["class-4"], stage:["prelims"], paper:["paper-1"],
        subject:["marathi","maths"], medium:["marathi"], exam_year:["2026"], academic_year:["2025-26"],
        set_id:["A"], resource_type:["previous-papers","notes"], source_authority:["exam_authority","user_upload"],
        ingestion_method:["fetch","dashboard_upload"], verification_status:["verified","unverified"],
        classification_status:["classified","staged"], indexing_status:["indexed","failed"],
      },
      known:2, ready:1, missing:1, failed:1,
      uploads:{failed:1}, runs:[{id:"20261220-120000", done:1, total:2}], active:true,
    };
  }
  else if (url === "/api/sources/preview" && options.method === "POST") {
    libraryActions.push({url, payload: JSON.parse(options.body)});
    data = {id:"9".repeat(32), preview:{config_errors:[], proposed_path:"msce-scholarship/class-4/paper-1/maths/notes/ambiguous.pdf"}};
  }
  else if (url.startsWith("/api/sources/process/") && options.method === "POST") {
    libraryActions.push({url, form: new URLSearchParams(options.body)});
    data = {id:"9".repeat(32), status:"processing"};
  }
  else if (url.startsWith("/api/v2/editor/lesson?")) {
    v2EditorCalls.push({method: "GET", url});
    data = {
      lesson_id: "l1",
      lesson_path: "lessons/l1.json",
      lesson_revision: "rev-1",
      theme: "chai_hybrid",
      slide_count: 1,
      slides: [{
        slide_id: "intro",
        slide_index: 1,
        kind: "concept",
        read_only: false,
        editable: true,
        editable_fields: ["title", "bullets", "narration"],
        fields: {title: "पहिले तुमचे काम", bullets: ["बिंदू एक"], narration: ["पहिले तुमचे काम"]},
        quick_actions: [
          {action_id: "simplify_text", label: "Simplify text", description: "Shorten slide points", available: true},
          {action_id: "switch_constrained_layout", label: "Switch Approved Layout", description: "Change layout", available: true, requires_payload: true, allowed_values: ["concept_split", "worked_example_steps"]},
          {action_id: "request_original_diagram_for_blocked_crop", label: "Request Original Diagram", description: "Replace blocked crop", available: false, reason: "Available only when a textbook crop on this slide is blocked or unverified."},
        ],
      }],
    };
  }
  else if (url === "/api/v2/editor/slide/edit" && options.method === "POST") {
    const body = JSON.parse(options.body);
    v2EditorCalls.push({method: "POST", url, body, headers: options.headers || {}});
    data = {
      lesson_revision: "rev-2",
      dirty_chunk_ids: [body.slide_id],
      message: "Slide saved.",
      rerender: body.rerender ? {rerendered: true, status: "updated", rendered_chunks: [body.slide_id], reused_chunks: ["s2"], stitched: true, message: "Updated 1 changed slide(s) and rebuilt the video (1 unchanged slide(s) reused)."} : undefined,
    };
  }
  else if (url === "/api/v2/editor/slide/quick-action" && options.method === "POST") {
    const body = JSON.parse(options.body);
    v2EditorCalls.push({method: "POST", url, body, headers: options.headers || {}});
    data = {lesson_revision: "rev-3", summary: "Simplified slide text."};
  }
  else if (url.startsWith("/api/v2/coverage?")) {
    v2EditorCalls.push({method: "GET", url});
    data = {
      total_items: 3,
      summary: {total: 3, ready: 2, needs_work: 1},
      items: [{item_id: "l1", title: "डोंगरदादा", status: "ready"}, {item_id: "l2", title: "आनंदी-आनंद गडे", status: "needs_work"}],
    };
  }
  else if (url.startsWith("/api/planner?") && options.method !== "POST") data = plannerData;
  else if (url.startsWith("/api/batch?")) ({status, data} = batchResponse);
  else if (url.startsWith("/api/planner?") && options.method === "POST") {
    const form = new URLSearchParams(options.body);
    plannerChanges.push(form);
    if (creationError && form.get("action") === "run_selected") return {
      ok:false, status:409, text:async () => JSON.stringify({error:"Worker active."})
    };
    if (form.get("action") === "add_many") {
      const ids = JSON.parse(form.get("ids"));
      const topics = form.get("topics").split("\n");
      plannerData = {...plannerData, revision:"r2", available_count:2, total_count:2,
        rows:[...plannerData.rows, {position:2,episode:ids[0],topic:topics[0],
          status:"Needs input",display_status:"Needs lesson",source_readiness:"ready",
          next_action:"Create or add a lesson",run_id:null,can_move_up:true,can_move_down:false}]};
      data = {plan:plannerData};
    } else if (form.get("action") === "sync_syllabus") {
      data = {plan:plannerData, result:{message:"Synced 1 lesson from the syllabus."}};
    } else if (form.get("action") === "pause") {
      data = {plan:plannerData};
    } else if (form.get("action") === "check_lesson") {
      data = {plan:plannerData, result:{episode:form.get("episode"), ok:false, notes:[],
        problems:["Opening: the spoken text has digits (“2”). Write numbers as words."]}};
    } else if (form.get("action") === "save_lesson") {
      data = {plan:plannerData, result:{episode:form.get("episode"), finished:false, missing:["Recap points"],
        warnings:[], message:"Saved. ex01 is still a draft until every part is filled in."}};
    } else if (form.get("action") === "edit_topic") {
      data = {plan:plannerData, result:{episode:form.get("episode"), topic:form.get("topic"),
        message:"Topic of " + form.get("episode") + " saved."}};
    } else if (form.get("action") === "move_draft") {
      data = {plan:plannerData, result:{episode:form.get("episode"), moved:"draft-backups/ex01.json",
        message:"The empty draft of ex01 was moved aside."}};
    } else {
      data = {run_id:"run-123", action:form.get("action"),
        skipped:[{episode:"ex09", reason:"Needs content: ex09 is still a draft."}]};
      generationJobs = [{
        id:"run-123", type:"workflow", stage:"render", action:"pipeline", status:"running",
        progress:0, preview_only:form.get("voice") === "silent",
        results:[{episode:"ex01",stage:"render",status:"running"},
          {episode:"ex02",stage:"script",status:"needs_input",error_code:"DRAFT",
            message:"Needs content: ex02 is still a draft."}]
      }];
    }
  }
  else throw Error(url);
  return {ok:status < 400,status,json:async()=>data,text:async()=>JSON.stringify(data)};
};
await import("../src/vlp/dashboard/static/js/app.js");
document.dispatchEvent(new Event("DOMContentLoaded"));console.log("Initialised");
await tick();
const previewSelector = 'select[aria-label="Choose a series while details load"]';
assert($(previewSelector));
change(previewSelector, "math");
assert.equal($$("#view-container li").length, 600);
releaseBoard();
await tick();
assert.equal($("#series-filter").value, "math");
change("#series-filter", "");
assert.equal($$("tbody tr").length,25);
assert($$(".pill").some(pill => pill.textContent === "Needs review"));
change("#series-filter","math");
change("#stage","rendered");
change("#search","addition","input");
assert.equal($(".stat-value").textContent,"30");
$("#next-page").click();
assert.match($("#result-count").textContent,/26–30/);
$("th[data-field=id] button").click();
assert.equal($("th[data-field=id]").getAttribute("aria-sort"),"descending");
$("#compact").click();
assert($("table").classList.contains("compact"));
$(".column-list input").click();
assert($("th[data-field=topic]").hidden);
$("#nav-toggle").click();
assert($("#navigation").hidden);
$("#nav-toggle").click();
const name = $(".preview").getAttribute("aria-label").split(" · ")[1].replace(" / ","/");
console.log("Board checked");$(".preview").click();
await tick();
assert.equal(location.hash, "#approval/"+name);
const first = $("video");
assert(first && !first.autoplay);
first.dispatchEvent(new Event("loadedmetadata"));
assert.equal($$(".timeline-step").length,2);
$(".timeline-step:last-child").click();
assert.equal(first.currentTime,17);
change("#speed","1.5");
assert.equal(first.playbackRate,1.5);
change("#inspector-size","41","input");
assert.equal($(".approval-view").style.getPropertyValue("--inspector-width"),"41%");
key("w");
assert($(".approval-view").classList.contains("wide"));
key("[");
await tick();
assert(paused && !first.isConnected && !first.hasAttribute("src"));
assert.equal($("video").currentTime,0);
assert.notEqual(location.hash, "#approval/"+name);
console.log("Media checked");history.back();
await tick();
assert.equal(location.hash, "#approval/"+name);
assert.equal($("#media-select").value,name);
history.forward();
await tick();
assert.notEqual($("#media-select").value,name);
key("1");
await tick();
assert.equal($("#series-filter").value,"math");
assert.equal($("#search").value,"addition");
assert($("table").classList.contains("compact"));
key("/");
assert.equal(document.activeElement?.id,"search");
key("2");
await tick();
assert($("#contact-grid"));
key("4");
await tick();
assert($(".quota-view"));
key("5");
await tick();
assert($(".health-view"));
key("7");
for (let i = 0; i < 200 && !$(".planner-view"); i++) await tick();
assert($(".planner-view"));
assert(!$(".planner-view .planner-sources-box"));
assert.equal($(".planner-view a[href='#sources']").textContent, "Open resource library");

if (process.argv.includes("--loading-only")) {
  const originalFetch = globalThis.fetch;
  const qaReads = [];
  let releaseStale;
  const staleReport = new Promise(resolve => { releaseStale = resolve; });
  let releaseStudio;
  const studio = new Promise(resolve => { releaseStudio = resolve; });
  let releaseIndex;
  const delayedIndex = new Promise(resolve => { releaseIndex = resolve; });
  globalThis.fetch = async (url, options) => {
    if (url.startsWith("/api/studio/series")) {
      await studio;
      const data = {series: ["language", "math"].map(series => ({
        series, title: series, topics: ["first", "second", "draft"].map(episode => ({
          episode, title: episode, has_video: episode !== "draft",
          status: episode === "draft" ? "not_started" : "rendered",
        })),
      }))};
      return {ok:true, json:async()=>data, text:async()=>JSON.stringify(data)};
    }
    if (url.startsWith("/api/qa/")) {
      qaReads.push({url, signal: options.signal});
      if (qaReads.length === 1) await staleReport;
      const status = url.endsWith("/second") ? "stale" : "recorded";
      return {ok: true, json: async () => ({status})};
    }
    if (url === "/api/episode-index?view=board") await delayedIndex;
    return originalFetch(url, options);
  };
  document.querySelector('[data-view="studio"]').click();
  for (let i = 0; i < 200 && !$(previewSelector); i++) await tick();
  change(previewSelector, "math");
  releaseStudio();
  await tick();
  assert.equal($(".bento-series-card.is-selected").dataset.series, "math");
  assert.deepEqual(qaReads.map(r => r.url), ["/api/qa/math/first"]);
  assert.match($("[data-selected-qa]").textContent, /Checking QA/);
  $('[data-select-topic="second"]').click();
  assert(qaReads[0].signal.aborted);
  releaseStale();
  await tick();
  assert.equal($("[data-selected-qa]").textContent, "Check QA");
  assert.equal($("[data-qa-badge]").textContent, "");
  $('[data-select-topic="draft"]').click();
  assert.equal(qaReads.length, 2);
  $('[data-select-topic="first"]').click();
  await tick();
  assert.equal($("[data-qa-badge]").textContent, "QA Passed");
  assert.equal(qaReads.length, 3);
  key("1");
  await tick();
  assert($("table"));
  releaseIndex();
  await tick();
  assert(!$(previewSelector));
  assert($("table"));
  // Simulate a transient outage, manual recovery and navigation during an active request.
  let attempts = 0;
  globalThis.fetch = async (url, options) => {
    if (url.startsWith("/api/snapshot?view=board")) {
      attempts++;
      if (attempts <= 2) return {ok:false, status:503};
    }
    return originalFetch(url, options);
  };
  $("#refresh-btn").click();
  await tick();
  change(previewSelector, "math");
  assert.match($("#view-container").textContent, /Retrying once/);
  const retryButton = "#view-container [role=status] button";
  for (let i = 0; i < 250 && !$(retryButton); i++) await tick();
  assert.equal(attempts, 2);
  assert.equal($(previewSelector).value, "math");
  $(retryButton).click();
  await tick();
  assert.equal(attempts, 3);
  assert.equal($("#series-filter").value, "math");
  assert($("table"));

  let plannerSignal;
  globalThis.fetch = async (url, options) => {
    if (url.startsWith("/api/planner?")) {
      plannerSignal = options.signal;
      return new Promise((_, reject) => plannerSignal.addEventListener("abort", () => reject(plannerSignal.reason)));
    }
    return originalFetch(url, options);
  };
  key("7");
  await tick();
  assert.equal(plannerSignal.aborted, false);
  key("1");
  await tick();
  assert(plannerSignal.aborted);
  assert($("table"));

  const {screenReads} = await import("../src/vlp/dashboard/static/js/navigation.js");
  const host = document.createElement("div");
  const reads = screenReads(host, {timeout: 10, delay: 1});
  let timeouts = 0;
  globalThis.fetch = async (_url, {signal}) => new Promise((_, reject) => {
    signal.addEventListener("abort", () => { timeouts++; reject(signal.reason); });
  });
  const pending = reads.read("/api/studio/series", response => response.json());
  for (let i = 0; i < 100 && !host.querySelector("button"); i++) await tick();
  assert.equal(timeouts, 2);
  assert.match(host.textContent, /timed out/);
  reads.cancel();
  await assert.rejects(pending, {name: "AbortError"});
  assert(!host.querySelector("button"));

  let bodies = 0;
  globalThis.fetch = async (_url, {signal}) => ({
    ok: true,
    json: async () => {
      if (++bodies === 2) return {series: []};
      return new Promise((_, reject) => signal.addEventListener("abort", () => reject(signal.reason)));
    }
  });
  const slowBody = screenReads(host, {timeout: 10, delay: 1});
  assert.deepEqual(await slowBody.read("/api/studio/series", r => r.json()), {series: []});
  assert.equal(bodies, 2);

  let invalid = 0;
  globalThis.fetch = async () => { invalid++; return {ok:false, status:400}; };
  await assert.rejects(screenReads(host).read("/api/planner", () => { throw Error("Bad series"); }), /Bad series/);
  assert.equal(invalid, 1);
  console.log("Dashboard loading checks passed");
  process.exit(0);
}

// Simulate two backend pages. A remount must recover state without hidden DOM inputs.
{
  const {showPlanner} = await import("../src/vlp/dashboard/static/js/planner.js");
  const {selectionMap, listState} = await import("../src/vlp/dashboard/static/js/list-controls.js");
  const a = selectionMap("test.first", ["same", "gone"]);
  a.toggle("same", true);
  a.toggle("gone", true);
  assert.equal(selectionMap("test.second", ["same"]).selected.size, 0);
  assert.deepEqual([...selectionMap("test.first", ["same"]).selected.keys()], ["same"]);
  localStorage.setItem("vlp.ui.test.corrupt", "{");
  assert.equal(listState("test.corrupt", {position:"Position"}).size, 10);
  const original = plannerData;
  const all = Array.from({length: 12}, (_, i) => ({
    ...original.rows[0], episode: "lesson-" + (i + 1), position: i + 1,
    quality_warnings: ["Missing source", "Missing source", "Wrong page", "Wrong answer"],
  }));
  const setPage = page => {
    plannerData = {...original, rows: all.slice(page * 10, page * 10 + 10), summary: all,
      page, size: 10, totalElements: 12, totalPages: 2, total_count: 12};
  };
  const host = document.querySelector(".planner-view").parentElement;
  const click = label => $$(".planner-queue button").find(b => b.textContent === label).click();
  const fetchPlanner = globalThis.fetch;
  const missing = {ok:false, text:async () => JSON.stringify({error:"Select an existing series."})};
  globalThis.fetch = async (url, options) => url.startsWith("/api/planner?") ? missing : fetchPlanner(url, options);
  await showPlanner(host, "missing");
  assert.equal($(".planner-guide h2").textContent, "Choose a series");
  assert($(".planner-actions .btn-primary").disabled);
  globalThis.fetch = async (url, options) => url.includes("series=missing") ? missing : fetchPlanner(url, options);
  await showPlanner(host, "missing");
  assert.match($(".planner-message").textContent, /previous series is unavailable/);
  assert.equal($(".planner-actions .btn-primary").textContent, "Select lessons to generate");
  assert($(".planner-actions .btn-primary").disabled);
  globalThis.fetch = fetchPlanner;
  plannerData = {...original, rows:[]};
  await showPlanner(host, "example");
  assert.equal($(".planner-guide h2").textContent, "No lessons found");
  // B.2: series hierarchy (including paperless exams) and filtered page selection
  plannerData = {
    ...original,
    series_options: ["example", "jnvst-mental", "msce-marathi"],
    series_catalog: [
      {key: "example", title: "Example", exam: "demo-exam", level: "class-5", paper: "paper-1", subject: "reasoning", language: "mr", episode_count: 12, active: true, invalid: false},
      {key: "jnvst-mental", title: "JNVST Mental Ability", exam: "jnvst", level: "class-5", paper: "", subject: "mental-ability", language: "mr", episode_count: 0, active: false, invalid: false},
      {key: "msce-marathi", title: "MSCE Marathi", exam: "msce-scholarship", level: "class-4", paper: "paper-1", subject: "marathi", language: "mr", episode_count: 8, active: false, invalid: false},
    ],
    rows: [
      {...all[0], episode: "lesson-1", display_status: "Available", status: "Available"},
      {...all[1], episode: "lesson-2", display_status: "Uploaded", status: "uploaded"},
    ],
    summary: [
      {...all[0], episode: "lesson-1", display_status: "Available", status: "Available"},
      {...all[1], episode: "lesson-2", display_status: "Uploaded", status: "uploaded"},
    ],
    page: 0, size: 10, totalElements: 2, totalPages: 1, total_count: 2,
  };
  await showPlanner(host, "example");
  assert.match($(".planner-breadcrumb").textContent, /demo-exam · class-5 · paper-1 · reasoning/);
  const paperFilter = $("#planner-filter-paper");
  assert(paperFilter);
  paperFilter.value = "__none__";
  paperFilter.dispatchEvent(new Event("change"));
  const paperlessOptions = [...$("#planner-series").options].map(o => o.value);
  assert(paperlessOptions.includes("jnvst-mental"));
  assert(!paperlessOptions.includes("msce-marathi"));
  assert(paperlessOptions.includes("example")); // active series stays selectable
  const jnvstText = [...$("#planner-series").options].find(o => o.value === "jnvst-mental").textContent;
  assert.match(jnvstText, /jnvst · class-5 · mental-ability/);
  assert(!jnvstText.includes("paper-"));
  click("Select visible");
  assert.equal($('input[data-episode="lesson-1"]').checked, true);
  assert.equal($('input[data-episode="lesson-2"]').checked, false);
  assert.match($(".planner-actions span").textContent, /^1 selected$/);
  click("Clear selection");
  plannerData = original;
  all[0].silent_preview = true;
  all[0].can_run = true;
  all[1].can_import_workspace = true;
  all[9].images = [1,2,3,4].map(key => ({key:"crop"+key, can_preview:true}));
  all[9].image_slides = [];
  setPage(0);
  await showPlanner(host, "example");
  const priorConfirm = window.confirm;
  const priorFetch = globalThis.fetch;
  const requests = [];
  globalThis.fetch = async (url, options) => {
    if (options?.method !== "POST") return priorFetch(url, options);
    requests.push({url, fields:new URLSearchParams(options.body)});
    return {ok:false, status:409, text:async () => '{"error":"Test conflict"}'};
  };
  window.confirm = () => false;
  click("Generate audio");
  assert.equal(requests.length, 0);
  window.confirm = () => true;
  click("Generate audio");
  await tick();
  assert.equal(requests[0].fields.get("voice"), "edge");
  assert.equal(requests[0].fields.get("episodes"), '["lesson-1"]');
  const picker = $('.planner-row-actions input[type="file"]');
  Object.defineProperty(picker, "files", {value:[{name:"lesson.json", size:2, text:async () => "{}"}]});
  click("Import workspace");
  await tick();
  assert.match(requests[1].url, /^\/api\/workspace\?/);
  assert.equal(requests[1].fields.get("episode"), "lesson-2");
  assert.equal(requests[1].fields.get("rev"), "r1");
  window.confirm = priorConfirm;
  globalThis.fetch = priorFetch;
  assert.equal($$(".lesson-details[open]").length, 0);
  assert.equal($(".lesson-details").querySelectorAll(".planner-reason").length, 3);
  click("Expand all");
  assert.equal($$(".lesson-details[open]").length, 10);
  $('.planner-table input[data-episode="lesson-10"]').click();
  $(".planner-edit-topic").click();
  click("Next");
  await tick();
  assert($(".planner-topic-form"));
  assert.match($(".planner-queue").textContent, /Save or cancel/);
  $(".planner-edit-topic").click();
  setPage(1);
  click("Next");
  await tick();
  assert(paths.some(path => path.includes("/api/planner?") && path.includes("page=1")));
  assert.equal($$(".lesson-details[open]").length, 2);
  $('.planner-table input[data-episode="lesson-11"]').click();
  await showPlanner(host, "example");
  assert.match($(".list-actions").textContent, /2 selected/);
  assert.equal($(".list-selected p").textContent, "lesson-10, lesson-11");
  assert($('.planner-table input[data-episode="lesson-11"]').checked);
  click("Collapse all");
  setPage(0);
  click("Previous");
  await tick();
  assert($('.planner-table input[data-episode="lesson-10"]').checked);
  assert.equal($$(".lesson-details[open]").length, 0);
  const sort = $('.list-controls select[name="sort"]');
  sort.value = "topic";
  sort.dispatchEvent(new Event("change"));
  await tick();
  assert(paths.some(path => path.includes("sort=topic")));
  assert.equal(listState("planner-list.example", {position:"Position", topic:"Topic"}).sort, "topic");
  assert.match($(".list-actions").textContent, /2 selected/);
  const posts = [];
  globalThis.fetch = async (url, options) => {
    if (url === "/api/themes") return {ok:true, text:async()=>JSON.stringify({
      themes:[{name:"chai_light"}], series_theme:"chai_light"
    })};
    if (options?.method !== "POST") return priorFetch(url, options);
    posts.push([url, Object.fromEntries(options.body)]);
    return {ok:posts.length !== 2, text:async()=> '{"error":"Lesson missing"}'};
  };
  $("#planner-start").dispatchEvent(new Event("submit",{cancelable:true}));
  await tick();
  assert.equal($(".video-confirm h2").textContent, "Generating 2 lessons");
  assert.equal($$(".video-frames img").length, 3);
  assert.match($(".video-frames img").src, /lesson-image.*episode=lesson-10&crop=crop1&placement=1/);
  assert.match($(".video-themes img").src, /themes.preview.chai_light[?]scene=hook/);
  $(".video-themes input[value=chai_light]").click();
  assert.equal(posts.length, 0);
  assert($$(".video-frames img").every(img => img.src.includes("theme=chai_light")));
  $(".video-actions .btn-primary").click();
  await tick();
  assert.deepEqual(posts.map(([url,f])=>[url,f.episode,f.theme]), [
    ["/api/themes/lesson","lesson-10","chai_light"], ["/api/themes/lesson","lesson-11","chai_light"]
  ]);
  assert.match($(".video-confirm [role=alert]").textContent, /Lesson missing/);
  const retry = $(".video-actions .btn-primary");
  retry.click();
  retry.click();
  await tick();
  assert.equal(posts.length, 4);
  assert.equal(posts[2][1].episode, "lesson-11");
  assert.equal(posts[3][1].action, "run_selected");
  assert.match($(".planner-message").textContent, /No valid batch ID/);
  assert(!location.hash.startsWith("#batch"));
  assert.deepEqual(JSON.parse(posts[3][1].episodes), ["lesson-10","lesson-11"]);
  // B.3: drawer theme override, catalog failure fallback, focus return, and off-page placement notice
  all[0].theme = "chai_dark";
  setPage(0);
  globalThis.fetch = async (url, options) => {
    if (url === "/api/themes") return {ok:false, text:async () => '{"error":"Catalog down"}'};
    return priorFetch(url, options);
  };
  await showPlanner(host, "example");
  const detailsOpener = $(".planner-details");
  detailsOpener.click();
  await tick();
  assert($(".lesson-drawer"));
  assert.match($(".lesson-drawer").textContent, /Theme override: chai dark/);
  assert.match($(".lesson-drawer").textContent, /Themes unavailable\. Your current settings will be used\./);
  assert.equal($('.lesson-drawer .video-themes input[value=""]').checked, true);
  assert.equal($(".lesson-drawer .video-actions .btn-primary").disabled, false);
  const narration = $(".lesson-drawer .video-actions select");
  assert.equal(narration.value, "mr-gemini-kore");
  assert.equal(narration.options.length, 7);
  $(".lesson-drawer .video-actions .btn:not(.btn-compact):not(.btn-primary)").click();
  assert.equal(document.activeElement, detailsOpener);
  // Off-page placement notice: lesson-10 loaded (page 0), lesson-11 not loaded
  $("#planner-start").dispatchEvent(new Event("submit",{cancelable:true}));
  await tick();
  assert.match($(".video-confirm").textContent, /off-page selection: lesson-11/);
  $(".video-confirm .video-actions button").click();
  // B.4: duplicate generation submission guard + client-side batch limits (32 generation, 100 video)
  let releaseGen;
  let genPosts = 0;
  globalThis.fetch = async (url, options) => {
    if (url === "/api/generation" && options?.method === "POST") {
      genPosts++;
      await new Promise(resolve => { releaseGen = resolve; });
      return {ok:true, text:async () => '{"job":{"id":"g1"},"skipped":[]}'};
    }
    return priorFetch(url, options);
  };
  $("#planner-generation").dispatchEvent(new Event("submit",{cancelable:true}));
  $("#planner-generation").dispatchEvent(new Event("submit",{cancelable:true}));
  assert.equal(genPosts, 1);
  releaseGen();
  await tick();
  // Simulate 101 selected episodes: generation disabled (>32), video disabled (>100), no dialog/POST
  const many = Array.from({length: 101}, (_, i) => ({
    ...original.rows[0], episode: "m-" + (i + 1), position: i + 1,
    display_status: "Available", status: "Available",
  }));
  localStorage.setItem("vlp.ui.planner-selection.example", JSON.stringify(many.map(r => r.episode)));
  plannerData = {...original, rows: many.slice(0, 10), summary: many, page: 0, size: 10,
    totalElements: 101, totalPages: 11, total_count: 101};
  await showPlanner(host, "example");
  assert.equal($("#planner-generation button").disabled, true);
  assert.equal($("#planner-start button").disabled, true);
  let overLimitPosts = 0;
  globalThis.fetch = async (url, options) => {
    if (options?.method === "POST") overLimitPosts++;
    return priorFetch(url, options);
  };
  $("#planner-generation").dispatchEvent(new Event("submit",{cancelable:true}));
  $("#planner-start").dispatchEvent(new Event("submit",{cancelable:true}));
  await tick();
  assert.equal(overLimitPosts, 0);
  assert.equal($(".video-confirm"), null);
  assert.match($(".planner-generation-status").textContent, /at most 32/);
  assert.match($(".planner-message").textContent, /at most 100/);
  localStorage.removeItem("vlp.ui.planner-selection.example");
  setPage(0);
  await showPlanner(host, "example");
  globalThis.fetch = priorFetch;
  click("Reset");
  await tick();
  click("Clear selection");
  assert.equal($$(".planner-table input:checked").length, 0);
  plannerData = original;
  await showPlanner(host, "example");
  await tick();
}
assert.equal($$(".planner-table img, .planner-table script").length,0);
assert($(".planner-table").textContent.includes("<img src=x onerror=alert(1)>"));
$("#planner-mode").value = "single";
$("#planner-mode").dispatchEvent(new Event("change",{bubbles:true}));
$("#planner-topics").value = "<script>alert(1)</script>";
$("#planner-topics").dispatchEvent(new Event("input",{bubbles:true}));
assert.equal($(".planner-preview-row input").value,"ex02");
$("#planner-add").dispatchEvent(new Event("submit",{bubbles:true,cancelable:true}));
await tick();
assert.equal(plannerChanges[0].get("token"),"test-token");
assert.equal(plannerChanges[0].get("rev"),"r1");
assert.equal(plannerChanges[0].get("action"),"add_many");
assert.equal(plannerChanges[0].get("mode"),"single");
assert.equal(plannerChanges[0].get("topics"),"<script>alert(1)</script>");
assert.equal($$(".planner-table script").length,0);
const generationEpisode = $('.planner-table input[data-episode="ex02"]');
generationEpisode.checked = true;
generationEpisode.dispatchEvent(new Event("change",{bubbles:true}));
assert.equal($("#planner-generation button").disabled,false);
$("#planner-generation").dispatchEvent(new Event("submit",{bubbles:true,cancelable:true}));
await tick();
assert.equal(generationChanges[0].get("token"),"test-token");
assert.deepEqual(JSON.parse(generationChanges[0].get("episodes")),["ex02"]);
assert.equal(generationChanges[0].get("provider"),"manual");
assert.equal(generationChanges[0].get("action"),"script");
assert($(".planner-progress-list").textContent.includes("content/lessons/example/ex02.json"));
assert.match($('.planner-progress-row[data-episode="ex02"]').textContent,/draft created/);
assert.equal($("#planner-voice").value,"edge");
assert.equal($("#planner-start button").disabled,false);
$('.planner-table input[data-episode="ex02"]').closest("tr").querySelector("strong").click();
await tick();
assert($(".lesson-drawer[open]"));
creationError = true;
const beforeFailure = location.hash;
$(".lesson-drawer .video-actions .btn-primary").click();
await tick();
assert.deepEqual(JSON.parse(plannerChanges.at(-1).get("episodes")), ["ex02"]);
assert.equal(plannerChanges.at(-1).get("voice"), "edge");
assert.equal(location.hash, beforeFailure);
assert.match($(".planner-message").textContent, /Worker active/);
creationError = false;
plannerChanges.pop();
$("#planner-start").dispatchEvent(new Event("submit",{bubbles:true,cancelable:true}));
await tick();
assert.equal($(".video-confirm h2").textContent, "Generating 1 lesson");
assert.match($(".video-confirm").textContent, /No slide previews available/);
$(".video-actions button").click();
await tick();
assert(!plannerChanges.some(change => change.get("action") === "run_selected"));
$("#planner-start").dispatchEvent(new Event("submit",{cancelable:true}));
await tick();
$(".video-actions .btn-primary").click();
await tick();
const runChange = plannerChanges.find(change => change.get("action") === "run_selected");
assert(runChange);
assert.deepEqual(JSON.parse(runChange.get("episodes")),["ex02"]);
assert.equal(runChange.get("voice"),"edge");
assert.equal(location.hash, "#batch/run-123");
window.dispatchEvent(new Event("popstate"));
await tick();
assert.match($("#planner-batch").textContent,/run-123 started/);
assert.match($("#planner-batch").textContent,/Not started: Needs content: ex09/);
assert.equal($(".planner-batch-back").getAttribute("href"), "#planner");
$('[data-view="planner"]').click();
await tick();
assert.equal($("#planner-series").value, "example");
assert.equal($("#planner-run-summary a").getAttribute("href"), "#batch/run-123");
assert.equal($(".planner-generation-job a").getAttribute("href"),"#batch/run-123");
assert(!$(".planner-generation-job button"));
assert(!$(".planner-progress-row"));
assert(scheduled.some(item => item.delay === 30000));
assert(scheduled.some(item => item.delay === 5000));
generationJobs = [{...generationJobs[0], status:"completed", progress:100,
  results:[{episode:"ex01",stage:"preview",status:"ready_for_review"}]}];
assert(!scheduled.some(item => item.delay === 2500));
const pollCount = scheduled.length;
Object.defineProperty(document, "hidden", {configurable:true,value:true});
document.dispatchEvent(new Event("visibilitychange"));
assert.equal(scheduled.length,pollCount);
Object.defineProperty(document, "hidden", {configurable:true,value:false});
document.dispatchEvent(new Event("visibilitychange"));
await tick();
assert.equal(scheduled.at(-1).delay,30000);
failJobsRequest = true;
document.dispatchEvent(new Event("visibilitychange"));
await tick();
assert.equal(scheduled.at(-1).delay,60000);
failJobsRequest = false;
document.dispatchEvent(new Event("visibilitychange"));
await tick();
assert.equal(scheduled.at(-1).delay,30000);
assert(paths.every(url => url.startsWith("/api/")));

// Sprint 3: plain choices, the lesson form, Check lesson, Move draft aside, retry notes, approval steps.
assert.deepEqual([...$("#planner-generation-provider").options].map(option => option.textContent),
  ["I'll write it myself", "Build it from a template file"]);
assert(!$(".planner-view").textContent.includes("Offline provider"));
assert(!$(".planner-view").textContent.includes("Script action"));
assert(!$(".planner-view").textContent.includes("Manual draft"));
assert($('#planner-generation-action option[value="plan-only"]').disabled);
$(".planner-finish").closest("tr").querySelector(".planner-details").click();
await tick();
$(".lesson-drawer .planner-finish").click();
assert($(".planner-lesson-form"));
$("#lesson-ex01-title").value = "Title";
$("#lesson-ex01-hook").value = "नमस्कार";
$("#lesson-ex01-points").value = "one\n\ntwo";
$("#lesson-ex01-options-1").value = "A";
$("#lesson-ex01-options-2").value = "B";
$("#lesson-ex01-answer").value = "2";
$(".planner-lesson-form").dispatchEvent(new Event("submit",{bubbles:true,cancelable:true}));
await tick();
assert.equal(plannerChanges.at(-1).get("action"),"save_lesson");
assert.equal(plannerChanges.at(-1).get("episode"),"ex01");
const savedLesson = JSON.parse(plannerChanges.at(-1).get("lesson"));
assert.deepEqual(savedLesson.points,["one","two"]);
assert.deepEqual(savedLesson.options,["A","B"]);
assert.equal(savedLesson.answer,"2");
assert.equal(savedLesson.title,"Title");
assert.match($(".planner-message").textContent,/still a draft/);
assert.match($(".planner-check-result").textContent,/Still empty: Recap points/);
$(".planner-check").click();
await tick();
assert.equal(plannerChanges.at(-1).get("action"),"check_lesson");
assert.match($(".planner-check-result").textContent,/1 to fix/);
assert.match($(".planner-check-result").textContent,/Write numbers as words/);
window.confirm = () => true;
$(".planner-move-draft").click();
await tick();
assert.equal(plannerChanges.at(-1).get("action"),"move_draft");
assert.match($(".planner-message").textContent,/moved aside/);
generationJobs = [{id:"generation-9", type:"generation", provider:"template", action:"script", status:"failed",
  progress:100, results:[{episode:"ex01", status:"failed", error_code:"TEMPLATE_MISSING",
    message:"No template file for ex01.",
    retry_note:"Retrying will not help until this is fixed: No template file for ex01."}]}];
document.dispatchEvent(new Event("visibilitychange"));
await tick();
const failedCard = $('.planner-progress-row[data-episode="ex01"]');
assert.match(failedCard.textContent,/Build it from a template file · lesson · failed/);
assert.match(failedCard.textContent,/No template file for ex01/);
assert.match(failedCard.textContent,/Retrying will not help/);
assert(!failedCard.textContent.includes("TEMPLATE_MISSING"));
const blockedRetry = failedCard.querySelector("button.planner-retry");
assert(blockedRetry.disabled && blockedRetry.textContent === "Retry can't help yet");
assert($(".planner-retry-all").disabled);
assert.match($(".planner-approval").textContent,/Approval stays with you/);
const plannerModule = await import("../src/vlp/dashboard/static/js/planner.js");
{
  const rows = [
    {id:"1", topic:"Shapes", objective:"Count sides", requires:[], stage:"Uncovered", episodes:{}},
    {id:"2", topic:"Shapes", objective:"Triangles", requires:["1"], stage:"Reviewed",
      episodes:{ex01:"Reviewed", ex02:"Planned"}, weight:15}
  ];
  const panel = plannerModule.syllabusPanel({syllabus:rows});
  assert.equal(panel.querySelectorAll("li").length, 2);
  assert.match(panel.textContent, /2 objectives · 1 uncovered/);
  assert.match(panel.textContent, /Requires 1.*ex01 \(Reviewed\).*ex02 \(Planned\)/);
  assert.match(panel.textContent, /Weight unknown/);
}
await assert.rejects(plannerModule.workspaceFields([{name:"final.mp4"}], "ex04"), /MP4/);
assert.deepEqual(await plannerModule.workspaceFields([
  {name:"lesson.json", size:2, text:async () => "{}"},
  {name:"a.png", size:1, arrayBuffer:async () => Uint8Array.of(1).buffer},
], "ex04"), {action:"import_workspace", episode:"ex04", lesson:"{}", figures:'{"a.png":"AQ=="}'});
const approvalPlan = plannerModule.approvalSteps([
  {episode:"a", topic:"A", display_status:"Needs approval", preview:true},
  {episode:"b", display_status:"Ready to render"},
]);
assert.equal(approvalPlan.length,1);
assert.equal(approvalPlan[0].episode,"a");
assert(approvalPlan[0].steps.length === 3 && approvalPlan[0].steps.every(step => !/vlp |--by|terminal/i.test(step)));
assert.deepEqual(plannerModule.retryableEpisodes({results:[
  {episode:"a", status:"failed"}, {episode:"b", status:"failed", retry_note:"x"}, {episode:"c", status:"draft"},
]}), ["a"]);
console.log("Sprint 3 Planner form, Check lesson, move draft, retry notes and approval steps passed");
// Sprint 4: batch tracking on the Planner, one row per lesson, history, filters, IST times, topic edits.
{
  const planner = await import("../src/vlp/dashboard/static/js/planner.js");
  assert.match(planner.istTime("2026-12-16T19:52:00Z"), /^17 Dec,? 1:22 AM IST$/);
  assert.equal(planner.istTime(Date.UTC(2026, 11, 16, 18, 30) / 1000), planner.istTime("2026-12-17T00:00:00+05:30"));
  assert.match(planner.istTime(0), /1 Jan,? 5:30 AM IST/);
  for (const bad of [null, undefined, "", "not a date", true, NaN]) assert.equal(planner.istTime(bad), "");
  assert.deepEqual(parseRoute("#batch/abc"), {view:"batch", key:"abc"});
  assert.equal(parseRoute("#batch/a/b").key, "!");
  assert.equal(planner.batchRun(""), "run-123");
  assert.equal(planner.batchHref("abc"), "#batch/abc");
  assert.equal(planner.batchHref("abc", "a b&c"), "#batch/abc");

  const jobs = [
    {id:"run-new", type:"workflow", status:"running", progress:50, updated_utc:"2026-12-16T10:00:00Z",
      results:[{episode:"ex01", stage:"render", status:"running", updated_utc:1797415200},
        {episode:"ex02", stage:"qa", status:"needs_input", error_code:"QA_FAILED", message:"Too short."}]},
    {id:"gen-2", type:"generation", provider:"template", action:"script", status:"failed", progress:100,
      updated_utc:"2026-12-15T10:00:00Z", results:[{episode:"ex01", status:"generated"},
        {episode:"ex03", status:"failed", error_code:"GENERATION_FAILED", message:"Failed."},
        {episode:"ex04", status:"failed", error_code:"KEY_MISSING", retry_note:"Nothing changed since ex04 failed."},
        {status:"failed"}]},
    {id:"gen-1", type:"generation", provider:"manual", action:"script", status:"completed", progress:100,
      updated_utc:"2026-12-14T10:00:00Z", results:[{episode:"ex01", status:"draft"}, {episode:"ex05", status:"weird"}]},
  ];
  const progress = planner.lessonProgress(jobs);
  assert.deepEqual(progress.rows.map(row => row.episode), ["ex01", "ex02", "ex03", "ex04", "ex05"]);
  const ex01 = progress.rows[0];
  assert.equal(ex01.kind, "video");
  assert.equal(ex01.history.length, 2);
  assert.deepEqual(ex01.history.map(item => item.result.status), ["generated", "draft"]);
  assert.equal(ex01.updated, 1797415200);
  assert.deepEqual(progress.counts, {all:5, working:2, needs_you:1, ready:0, failed:2, done:0});
  assert.deepEqual(planner.lessonProgress([]), {rows:[], counts:{all:0, working:0, needs_you:0, ready:0, failed:0, done:0}});
  assert.deepEqual(planner.lessonProgress(undefined).rows, []);
  assert.deepEqual(planner.retryGroups(progress.rows), [{provider:"template", action:"script", episodes:["ex03"]}]);
  assert.deepEqual(planner.retryGroups([]), []);

  // Many lessons stay one row each, with counts and filters, not hundreds of cards.
  generationJobs = Array.from({length: 40}, (_, job) => ({
    id:"gen-" + job, type:"generation", provider:"manual", action:"script", status:"completed", progress:100,
    updated_utc:new Date(Date.UTC(2026, 11, 16, 0, 40 - job)).toISOString(),
    results:Array.from({length: 8}, (_, i) => ({episode:"ep" + i, status: i % 2 ? "draft" : "generated"})),
  }));
  document.dispatchEvent(new Event("visibilitychange"));
  await tick();
  assert.equal($$(".planner-progress-row").length, 8);
  assert.equal($$(".planner-generation-job").length, 0);
  assert.match($(".planner-progress-counts").textContent, /^8 lessons: 4 need you · 4 done$/);
  assert.match($('.planner-progress-row[data-episode="ep0"] .progress-history summary').textContent, /History \(39 older\)/);
  assert.match($('.planner-progress-row[data-episode="ep0"] .planner-progress-time').textContent, /IST$/);
  $('.progress-filter[data-filter="needs_you"]').click();
  assert.equal($$(".planner-progress-row").length, 4);
  assert($$(".planner-progress-row").every(row => row.dataset.group === "needs_you"));
  assert.equal($('.progress-filter[data-filter="needs_you"]').getAttribute("aria-pressed"), "true");
  $('.progress-filter[data-filter="ready"]').click();
  assert.equal($$(".planner-progress-row").length, 0);
  assert.match($(".planner-progress-list").textContent, /No lessons match this filter/);
  $('.progress-filter[data-filter="all"]').click();
  assert.equal($$(".planner-progress-row").length, 8);
  generationJobs = [];
  document.dispatchEvent(new Event("visibilitychange"));
  await tick();
  assert.match($(".planner-generation-jobs").textContent, /No lesson has been created/);

  const manager = planner.sourceManager("example");
  document.body.append(manager);
  await tick();
  assert($(".planner-source-row").textContent.includes("paper.pdf"));
  assert($(".source-rights").textContent.includes("Sample rights"));
  assert.equal($(".planner-sources-box summary").textContent, "Add PDF");
  assert.deepEqual([...$("#planner-source-kind").options].map(option => option.textContent),
    ["Auto-detect from PDF", "Textbook", "Syllabus", "Question paper", "Answer key", "Practice paper", "Notes"]);
  assert(!/optional|OCR/i.test($(".planner-sources-box").textContent));
  assert.match($(".planner-series-files").textContent, /Files this series uses/);
  assert.match($(".planner-series-files").textContent, /Balbharati Class 4 Marathi ✓: book\.pdf/);
  assert.match($(".planner-series-files").textContent, /Syllabus · syllabus\.pdf/);
  manager.remove();
  assert($(".planner-view a[href='#sources']"));
  assert(!$(".planner-view").textContent.includes("vlp sources"));

  // Start here: New series, then Lessons from the textbook.
  assert.equal($("#planner-setup h2").textContent, "Start here");
  $("#planner-new-series").click();
  await tick();
  assert.equal($("#planner-new-exam").value, "demo-exam");
  assert.equal($("#planner-new-language").value, "mr");
  assert.match($(".planner-new-books").textContent, /Balbharati Class 4 Marathi ✓ found on this PC/);
  change("#planner-new-subject", "maths");
  assert.match($(".planner-new-books").textContent, /not on this PC yet/);
  $("#planner-create-series").click();
  await tick();
  await tick();
  assert.equal(setupPosts.length, 1);
  assert.equal(setupPosts[0].get("token"), "test-token");
  assert.equal(setupPosts[0].get("subject"), "maths");
  await tick();
  // The new series opens with official syllabus objectives.
  assert.match($("#planner-syllabus-lessons").textContent, /1 not added yet/);
  assert.match($("#planner-syllabus-lessons").textContent, /<b>Addition<\/b>/);
  assert.equal($$("#planner-syllabus-lessons b").length, 0);
  const before = plannerChanges.length;
  $("#planner-sync-syllabus").click();
  await tick();
  assert.equal(plannerChanges[before].get("action"), "sync_syllabus");
  assert.equal($(".planner-message").textContent, "Synced 1 lesson from the syllabus.");

  // Exercise the separate textbook picker directly.
  const {lessonsPanel} = await import("../src/vlp/dashboard/static/js/setup.js");
  let selectedRefs;
  const picker = lessonsPanel("example", refs => { selectedRefs = refs; });
  document.body.append(picker);
  await tick();
  assert($("#planner-textbook-lessons"));
  assert.equal($$("#planner-textbook-lessons img").length, 0);
  assert.match($("#planner-textbook-lessons").textContent, /already added/);
  assert.match($("#planner-textbook-lessons").textContent, /pages 8–13 · not found in the syllabus/);
  assert.match($(".planner-syllabus-missing").textContent, /<b>Grammar<\/b>/);
  const ticks = $$("#planner-textbook-lessons input[data-ref]");
  assert.deepEqual(ticks.map(input => [input.checked, input.disabled]), [[false, true], [true, false]]);
  $("#planner-add-chapters").click();
  assert.deepEqual(selectedRefs, ["a".repeat(12) + "-3"]);
  picker.remove();
  // No terminal commands anywhere on the Planner.
  assert(!/vlp (signoff|approve)|--by/.test($(".planner-view").textContent));
  // A lesson that was never rendered gets no preview link.
  assert.equal($$(".planner-table .planner-watch").length, 0);

  // Sprint 7: lessons from the textbook. The textbook choice comes first; each row says what was read.
  const plainPlanner = plannerData;
  plannerData = {...plannerData, textbook_available:true, rows:[{...plannerData.rows[0],
    display_status:"Ready (from textbook)", next_action:"Select it and press Make videos",
    textbook:{step:"ready", label:"Template ready", chapter:"कौतुकाची थाप", pages:"8–13", book:"Balbharati",
      message:null, has_text:true}}]};

  // Edit a topic in the Planner.
  $(".planner-edit-topic").click();
  const topicInput = $(".planner-topic-form input");
  assert.equal(topicInput.value, "<img src=x onerror=alert(1)>");
  topicInput.value = "   ";
  $(".planner-topic-form").dispatchEvent(new Event("submit",{bubbles:true,cancelable:true}));
  await tick();
  assert.notEqual(plannerChanges.at(-1).get("action"), "edit_topic");
  assert.match($(".planner-topic-form").textContent, /Write a topic first/);
  topicInput.value = "  New   topic\tname ";
  $(".planner-topic-form").dispatchEvent(new Event("submit",{bubbles:true,cancelable:true}));
  await tick();
  assert.equal(plannerChanges.at(-1).get("action"), "edit_topic");
  assert.equal(plannerChanges.at(-1).get("episode"), "ex01");
  assert.equal(plannerChanges.at(-1).get("topic"), "New topic name");
  assert.match($(".planner-message").textContent, /Topic of ex01 saved/);
  assert.deepEqual([...$("#planner-generation-provider").options].map(option => option.textContent),
    ["From textbook (automatic)", "I'll write it myself", "Build it from a template file"]);
  assert.equal($("#planner-generation-provider").value, "textbook");
  assert.match($(".planner-provider-help").textContent, /Nothing is made up/);
  assert.match($(".planner-textbook").textContent, /Template ready — कौतुकाची थाप, pages 8–13/);
  assert.equal($(".planner-textbook a").textContent, "View the text it read");
  assert.equal($(".planner-textbook a").getAttribute("href"), "/api/textbook-text?series=example&episode=ex01");
  assert.match($(".planner-table").textContent, /Ready \(from textbook\)/);
  plannerData = plainPlanner;

  // Dedicated Batch view uses one row per lesson across attempts.
  batchResponse = {status:200, data:{
    run_id:"abcdef1234", series:"example", status:"partial", paused:false, voice:"edge", preview_only:false,
    created_utc:"2026-12-16T19:52:00Z", updated_utc:"2026-12-16T20:00:00Z", active:false,
    can_pause:false, can_resume:true,
    counts:{total:3, working:0, paused:0, needs_you:2, failed:0, ready:1, unchanged:0},
    lessons:[
      {episode:"ex01", topic:"<b>One</b>", stage:"preview", status:"ready_for_review", group:"ready", preview:true,
        updated_utc:"2026-12-16T20:00:00Z", message:null, left_waiting:false,
        history:[{run_id:"old1234567", stage:"qa", status:"needs_input", message:"Too short.",
          updated_utc:"2026-12-15T05:00:00Z"}]},
      {episode:"ex02", topic:"Two", stage:"qa", status:"needs_input", group:"needs_you", preview:false,
        message:"Too short.", left_waiting:true, history:[]},
      {episode:"ex03", topic:"Three", stage:"script", status:"needs_input", group:"needs_you", preview:false,
        message:"Needs content.", left_waiting:false, history:[]},
    ]}};
  const acts = [];
  const panel = planner.batchPanel("abcdef1234", {act: fields => { acts.push(fields); }, poll:false});
  document.body.append(panel);
  await tick();
  assert.match(panel.querySelector("h2").textContent, /Batch abcdef12 · partial/);
  assert.match(panel.querySelector(".planner-batch-meta").textContent, /Started 17 Dec,? 1:22 AM IST · Updated 17 Dec,? 1:30 AM IST/);
  assert.equal(panel.querySelector(".planner-batch-counts").textContent, "Waiting0Working0Needs you2Ready1Failed0Done0");
  assert.equal(panel.querySelectorAll(".planner-batch-row").length, 3);
  assert.equal(panel.querySelectorAll("b, img, script").length, 0);
  assert.equal(panel.querySelectorAll(".planner-watch").length, 1);
  assert.equal(panel.querySelector(".planner-watch").getAttribute("href"), "#approval/example/ex01");
  assert.match(panel.querySelector(".progress-history").textContent, /History \(1 older\).*Batch old12345.*Checking video quality · needs you/s);
  assert.match(panel.textContent, /Nothing changed yet since it stopped/);
  assert.equal(panel.querySelector(".planner-batch-pause").disabled, true);
  assert.equal(panel.querySelector(".planner-batch-resume").disabled, false);
  panel.querySelector(".planner-batch-resume").click();
  assert.deepEqual(acts.at(-1), {action:"continue", run:"abcdef1234"});
  panel.querySelector(".planner-batch-resume").click();
  assert.equal(acts.length, 1);
  await tick();
  panel.querySelector(".progress-history").open = true;
  const good = batchResponse;
  batchResponse = {status:503, data:{error:"Unavailable"}};
  await panel.reload();
  assert.match(panel.textContent, /Connection problem/);
  assert.equal(panel.querySelectorAll(".planner-batch-row").length, 3);
  batchResponse = {status:200, data:{...good.data, updated_utc:null}};
  await panel.reload();
  assert(panel.querySelector(".progress-history").open);
  assert(!panel.textContent.includes("Connection problem"));
  batchResponse = {status:200, data:{...batchResponse.data, status:"running", active:true, can_pause:true,
    can_resume:false, counts:{total:1, working:1, paused:0, needs_you:0, failed:0, ready:0, unchanged:0},
    lessons:[{episode:"ex01", topic:"One", stage:"render", status:"running", group:"working", preview:false,
      worker_stale:true, history:[]}]}};
  await panel.reload();
  assert.match(panel.querySelector(".planner-batch-counts").textContent, /Working1/);
  assert.equal(panel.querySelectorAll(".planner-watch").length, 0);
  assert.match(panel.textContent, /worker stopped responding/);
  panel.querySelector(".planner-batch-pause").click();
  assert.deepEqual(acts.at(-1), {action:"pause", run:"abcdef1234"});
  await tick();
  panel.remove();
  const job = batchResponse.data.lessons[0];
  batchResponse.data = {...batchResponse.data, can_resume:true, lessons:[
    {...job, episode:"z", status:"queued"}, {...job, worker_stale:false},
    {...job, episode:"a", status:"queued"}, {...job, episode:"bad", status:"failed",
      group:"failed", message:"Invalid audio", attempt:2, history:good.data.lessons[0].history},
    {...job, episode:"skip", status:"skipped", group:"unchanged"}
  ]};
  history.replaceState(null, "", "/ui/#batch/abcdef1234");
  window.dispatchEvent(new Event("popstate"));
  await tick();
  assert.equal($$(".batch-group[data-status=Working] li").length, 1);
  assert.deepEqual($$(".batch-group[data-status=Waiting] li").map(item => item.dataset.episode), ["z","a"]);
  assert.match($(".planner-batch-counts").textContent, /Waiting2Working1Needs you0Ready0Failed1Done1/);
  assert.match($(".batch-group[data-status=Failed]").textContent, /Invalid audio.*Attempt 2.*Too short/s);
  assert($(".planner-batch-resume").disabled);
  assert(!$$(".planner-batch button").some(btn => /stop|upload|approve|signoff|retry/i.test(btn.textContent)));
  const timerId = scheduled.length;
  assert.equal(scheduled.at(-1).delay, 5000);
  const initialFetch = globalThis.fetch;
  let finish;
  globalThis.fetch = () => new Promise(resolve => { finish = resolve; });
  const stale = $("#planner-batch");
  scheduled.at(-1).callback();
  globalThis.fetch = initialFetch;
  batchResponse = {status:503, data:{error:"Service unavailable"}};
  history.replaceState(null, "", "/ui/#batch/bad");
  window.dispatchEvent(new Event("popstate"));
  await tick();
  finish({ok:true, text:async () => JSON.stringify({...good.data,status:"completed"})});
  await tick();
  assert.match($("#planner-batch").textContent, /Service unavailable/);
  assert(!stale.textContent.includes("completed"));
  assert.deepEqual(scheduled.slice(timerId).map(timer => timer.delay).filter(Boolean), [60000]);
  const lastTimer = scheduled.length;
  batchResponse = {status:200, data:{...good.data, status:"completed", can_resume:false,
    lessons:[good.data.lessons[0]]}};
  $('[data-view="batch"]').click();
  await tick();
  assert(clearedTimers.includes(lastTimer));
  assert.equal(location.hash, "#batch/abcdef1234");
  assert.match($("#planner-batch").textContent, /completed/);
  assert(!scheduled.slice(lastTimer).some(timer => timer.delay));
  batchResponse = {status:404, data:{error:"Batch not found"}};
  const missing = planner.batchPanel("missing");
  await tick();
  assert.match(missing.textContent, /not found/);
  assert(!scheduled.slice(lastTimer).some(timer => timer.delay));
  // Exercise the real form encoders, including conflict and restart after an idle snapshot.
  const calls = [];
  const paused = {...good.data, status:"paused", paused:true, lessons:[
    {...good.data.lessons[1], status:"paused", group:"paused", left_waiting:false}
  ]};
  let busy = true;
  batchResponse = {status:200, data:paused};
  globalThis.fetch = async (url, options) => {
    if (options?.method !== "POST") return initialFetch(url, options);
    calls.push([url, Object.fromEntries(options.body)]);
    if (url.startsWith("/pause?")) {
      batchResponse.data = paused;
      return {ok:true};
    }
    if (busy) return {ok:false, status:409, text:async () => '{"error":"Worker active."}'};
    batchResponse.data = {...paused, active:true, status:"running", paused:false, can_pause:true,
      can_resume:false, lessons:[{...job, worker_stale:false}]};
    return {ok:true, text:async () => '{"run_id":"abcdef1234","action":"continue"}'};
  };
  const live = planner.batchPanel("abcdef1234");
  await tick();
  const resume = () => live.querySelector(".planner-batch-resume").click();
  resume();
  resume();
  await tick();
  assert.deepEqual(calls, [["/api/planner", {action:"continue", run:"abcdef1234", token:"test-token", series:"example"}]]);
  assert.match(live.textContent, /Worker active/);
  assert.match(live.textContent, /paused/);
  busy = false;
  resume();
  await tick();
  assert.equal(scheduled.at(-1).delay, 5000);
  const activeTimer = scheduled.length;
  live.querySelector(".planner-batch-pause").click();
  await tick();
  assert.deepEqual(calls.at(-1), ["/pause?run=abcdef1234", {token:"test-token"}]);
  assert(clearedTimers.includes(activeTimer));
  assert.equal(scheduled.length, activeTimer);
  assert(!live.querySelector(".planner-batch-resume").disabled);
  live.remove();
  // A paused batch whose worker died leaves a lesson "running" with worker_stale: Resume must work.
  const stuckCalls = [];
  const stuckLesson = {...job, episode:"lesson-0307", status:"running", group:"working", worker_stale:true};
  const pausedLesson = {...good.data.lessons[1], episode:"lesson-0308", status:"paused", group:"paused", left_waiting:false};
  const stuck = {...paused, status:"paused", paused:true, can_pause:false, can_resume:true,
    counts:{total:2, working:1, paused:1, needs_you:0, failed:0, ready:0, unchanged:0},
    lessons:[stuckLesson, pausedLesson]};
  batchResponse = {status:200, data:stuck};
  globalThis.fetch = async (url, options) => {
    if (options?.method !== "POST") return initialFetch(url, options);
    stuckCalls.push([url, Object.fromEntries(options.body)]);
    return {ok:true, text:async () => '{"run_id":"abcdef1234","action":"continue"}'};
  };
  const stuckPanel = planner.batchPanel("abcdef1234", {poll:false});
  document.body.append(stuckPanel);
  await tick();
  assert.match(stuckPanel.textContent, /worker stopped responding/);
  assert.equal(stuckPanel.querySelector(".planner-batch-resume").disabled, false);
  assert(!stuckPanel.textContent.includes("Pause requested. Running steps can finish."));
  stuckPanel.querySelector(".planner-batch-resume").click();
  await tick();
  assert.equal(stuckCalls.length, 1);
  assert.equal(stuckCalls[0][0], "/api/planner");
  assert.equal(stuckCalls[0][1].action, "continue");
  assert.equal(stuckCalls[0][1].run, "abcdef1234");
  // The same batch with a live (non-stale) worker still keeps Resume disabled while the step finishes.
  batchResponse = {status:200, data:{...stuck, lessons:[{...stuckLesson, worker_stale:false}, pausedLesson]}};
  await stuckPanel.reload();
  assert.equal(stuckPanel.querySelector(".planner-batch-resume").disabled, true);
  assert.match(stuckPanel.textContent, /Pause requested\. Running steps can finish\./);
  // Only a stale running lesson (nothing paused) is resumable too.
  batchResponse = {status:200, data:{...stuck, paused:false, lessons:[stuckLesson]}};
  await stuckPanel.reload();
  assert.equal(stuckPanel.querySelector(".planner-batch-resume").disabled, false);
  stuckPanel.remove();
  globalThis.fetch = initialFetch;
  planner.stopBatch();
  // History shares details and polling but never takes over the saved active run.
  const activeRun = planner.batchRun("");
  const requests = [];
  let empty = false;
  const old = {run_id:"old", created_utc:"2026-12-21T12:00:00Z", series:"other", exam:"Exam", paper:"P1", title:"Earlier lessons",
    voice:"silent", status:"completed", counts:{total:2, ready:2, needs_you:0, failed:0, working:0, waiting:0, done:0}};
  globalThis.fetch = async (url, options) => {
    if (url.startsWith("/api/batches?")) {
      const params = new URLSearchParams(url.split("?")[1]);
      requests.push(params);
      return {ok:true, json:async () => ({rows:empty ? [] : [old], page:Number(params.get("page")),
        size:Number(params.get("size")), totalElements:empty ? 0 : 12, totalPages:empty ? 0 : 2,
        statuses:["completed"], options:{exam:["Exam"],series:["other"],paper:["P1"]}})};
    }
    if (url === "/api/batch?run=old") return {ok:true, text:async () => JSON.stringify({...old,
      active:false, can_pause:false, can_resume:false, lessons:[
        good.data.lessons[0], {...good.data.lessons[0], episode:"gone", preview:false}
      ]})};
    return initialFetch(url, options);
  };
  async function route(hash) {
    history.replaceState(null, "", "/ui/" + hash);
    window.dispatchEvent(new Event("popstate"));
    await tick();
  }
  await route("#batch/history");
  assert.equal(requests.at(-1).get("size"), "10");
  assert.equal($(".batch-history [name=search]").value, "");
  assert.deepEqual($$(".batch-history [name=size] option").map(o => o.value), ["10","25","50"]);
  assert.match($(".batch-record").textContent, /2026/);
  assert.equal($(".batch-record a").getAttribute("href"), "#batch/history/old");
  for (const [name, value] of Object.entries({exam:"Exam", series:"other", paper:"P1", status:"completed",
      from:"2026-01-01", to:"2026-12-31"})) {
    change(".batch-history [name=" + name + "]", value);
    await tick();
    assert.equal(requests.at(-1).get(name), value);
  }
  $(".batch-history [name=search]").value = "Earlier";
  $(".batch-history form").dispatchEvent(new Event("submit", {cancelable:true}));
  await tick();
  $(".batch-history .list-pager button:last-child").click();
  await tick();
  assert.equal(requests.at(-1).get("page"), "1");
  const historyTimer = scheduled.length;
  await route("#batch/history/old");
  assert(!$(".planner-batch-controls button"));
  assert.equal($(".planner-watch").getAttribute("href"), "#approval/other/ex01");
  assert.match($("#planner-batch").textContent, /Video unavailable/);
  assert($(".progress-history"));
  assert.equal(planner.batchRun(""), activeRun);
  assert.equal(localStorage.getItem("vlp.ui.planner-series"), "example");
  assert(!scheduled.slice(historyTimer).some(item => item.delay === 5000));
  await route("#batch/history");
  assert.equal(requests.at(-1).get("page"), "1");
  assert.equal(requests.at(-1).get("search"), "Earlier");
  assert.equal($(".batch-history [name=paper]").value, "P1");
  empty = true;
  $$(".batch-history button").find(b => b.textContent === "Reset").click();
  await tick();
  assert.match($(".batch-history").textContent, /No batches yet/);
  // A historical resume is explicit and reuses the same run. Cancel never starts work.
  globalThis.fetch = initialFetch;
  batchResponse = {status:200, data:paused};
  const previousConfirm = window.confirm;
  const resumes = [];
  const archived = planner.batchPanel("abcdef1234", {
    historical:true, poll:false, act:fields => resumes.push(fields)
  });
  await tick();
  window.confirm = () => false;
  archived.querySelector(".planner-batch-resume").click();
  assert.equal(resumes.length, 0);
  window.confirm = message => message.includes("replace existing episode videos");
  archived.querySelector(".planner-batch-resume").click();
  await tick();
  assert.deepEqual(resumes, [{action:"continue", run:"abcdef1234"}]);
  window.confirm = previousConfirm;
  planner.stopBatch();
  globalThis.fetch = initialFetch;
  localStorage.removeItem("vlp.ui.batch-run");
  assert.match(planner.batchPanel(planner.batchRun("")).textContent, /No batch selected/);
  assert.match(planner.batchPanel("!").textContent, /Invalid batch ID/);
  history.replaceState(null, "", "/ui/?series=example&run=abcdef1234#planner");
  await planner.showPlanner($("#view-container"));
  await tick();
  assert.equal($("#planner-run-summary a").getAttribute("href"), "#batch/abcdef1234");
  assert(!$("#planner-batch"));
  history.replaceState(null, "", "/ui/#planner");
  console.log("Sprint 4 batch tracking, one row per lesson, history, filters, IST times and topic edits passed");
}

assert($("#planner-publish").classList.contains("publish-disabled"));
assert.equal($("#publish-preview-selected").disabled,true);
assert.equal($("#publish-preview-one").disabled,true);
assert.match($("#planner-publish .publish-state").textContent,/turned off/);
assert(!/vlp |--enable-publish/.test($("#planner-publish").textContent));
assert(!$("#planner-publish").textContent.includes("public,"));
console.log("Board, navigation, media lifecycle, timeline, Planner safety/actions and shortcuts passed");
const timersBeforeNotify = scheduled.length;
$("#notify-btn").click();
await tick();
assert.equal($("#notify-btn").getAttribute("aria-pressed"), "true");
assert.equal(scheduled.length, timersBeforeNotify + 1);
assert.equal(scheduled[timersBeforeNotify].delay, 30000);
await scheduled[timersBeforeNotify].callback();
const firstNotificationCount = FakeNotification.items.length;
assert(firstNotificationCount > 0);
assert(JSON.parse(window.localStorage.getItem("vlp.ui.notification-seen")).length > 0);
await scheduled[timersBeforeNotify + 1].callback();
assert.equal(FakeNotification.items.length, firstNotificationCount);
console.log("Notification opt-in, polling interval, persistence and deduplication passed");

const { publishPanel } = await import("../src/vlp/dashboard/static/js/publish.js");
publishEnabled = true;
let publishSelection = [];
const panel = publishPanel("example", () => publishSelection);
document.body.append(panel);
await tick();
const inPanel = selector => panel.querySelector(selector);
assert.equal(inPanel("#publish-preview-selected").disabled,false);
assert.deepEqual(Array.from(panel.querySelectorAll("#publish-privacy option")).map(option => option.value),["private","unlisted"]);
assert.equal(inPanel("#publish-privacy").value,"unlisted");
assert(panel.textContent.includes("@TestChannel"));
assert(panel.textContent.includes("not made for kids"));
assert(panel.textContent.includes("Rights licence: Sample rights"));
assert(panel.textContent.includes("Example lessons"));
inPanel("#publish-form").dispatchEvent(new Event("submit",{bubbles:true,cancelable:true}));
await tick();
assert.match(inPanel(".publish-state").textContent,/Tick the approved lessons/);
assert.equal(publishPosts.length,0);
publishSelection = ["ex01","ex02"];
inPanel("#publish-preview-one").click();
await tick();
assert.match(inPanel(".publish-state").textContent,/exactly one/);
inPanel("#publish-form").dispatchEvent(new Event("submit",{bubbles:true,cancelable:true}));
await tick();
assert.equal(publishPosts[0].url,"/api/publish/preview");
assert.equal(publishPosts[0].form.get("token"),"test-token");
assert.deepEqual(JSON.parse(publishPosts[0].form.get("episodes")),["ex01","ex02"]);
assert.equal(publishPosts[0].form.get("privacy"),"unlisted");
assert.equal(panel.querySelectorAll("img, script").length,0);
assert(inPanel(".publish-eligible").textContent.includes("<img src=x onerror=alert(1)>"));
assert(inPanel(".publish-ineligible").textContent.includes("Preview-only"));
const confirmButton = inPanel("#publish-confirm button");
assert.equal(confirmButton.disabled,true);
inPanel("#publish-confirmation").value = "upload 1 video";
inPanel("#publish-confirmation").dispatchEvent(new Event("input",{bubbles:true}));
assert.equal(confirmButton.disabled,true);
inPanel("#publish-confirmation").value = "UPLOAD 1 VIDEO";
inPanel("#publish-confirmation").dispatchEvent(new Event("input",{bubbles:true}));
assert.equal(confirmButton.disabled,false);
publishJobs = [{
  id:"b".repeat(32), type:"publish", series:"example", privacy:"unlisted", status:"partial", retry_possible:true,
  results:[
    {episode:"ex01",status:"uploaded",url:"https://youtu.be/VID1",message:null},
    {episode:"ex03",status:"failed",error_code:"UPLOAD_FAILED",message:"The upload failed.",
      terminal_command:"vlp upload --series example ex03 --privacy unlisted"},
    {episode:"ex04",status:"interrupted",error_code:"INTERRUPTED",message:"The upload stopped.",
      terminal_command:"vlp upload --series example ex04 --privacy unlisted"}
  ]
}];
inPanel("#publish-confirm").dispatchEvent(new Event("submit",{bubbles:true,cancelable:true}));
await tick();
assert.equal(publishPosts[1].url,"/api/publish/start");
assert.equal(publishPosts[1].form.get("nonce"),"nonce-1");
assert.equal(publishPosts[1].form.get("confirmation"),"UPLOAD 1 VIDEO");
assert.match(inPanel(".publish-state").textContent,/queued/);
const youtube = inPanel(".publish-job a");
assert.equal(youtube.getAttribute("href"),"https://youtu.be/VID1");
assert.equal(youtube.getAttribute("rel"),"noopener noreferrer");
assert.equal(inPanel(".publish-command"),null);
assert(!/vlp |terminal/i.test(panel.textContent));
assert.equal($("#planner-publish h2").textContent,"Upload approved videos");
assert(!panel.textContent.includes("--abandon"));
assert(!panel.textContent.includes("--allow-public"));
const retryButton = inPanel(".publish-job button");
assert.equal(retryButton.textContent,"Retry eligible failed uploads");
retryButton.click();
await tick();
assert.equal(publishPosts[2].url,"/api/publish/retry");
assert.equal(publishPosts[2].form.get("job"),"b".repeat(32));
assert(inPanel("#publish-confirm"));
// B.5: defense-in-depth rejects "public" even if returned by the server
const priorPublishFetch = globalThis.fetch;
globalThis.fetch = async (url, options) => {
  if (String(url).startsWith("/api/publish/status")) {
    return {ok:true, status:200, text:async () => JSON.stringify({
      enabled:true, privacy_options:["private","unlisted","public"], default_privacy:"public",
      channel:{handle:"@demo"}, made_for_kids:false, jobs:[],
    })};
  }
  return priorPublishFetch(url, options);
};
const guarded = publishPanel("example", () => []);
document.body.append(guarded);
await tick();
assert.deepEqual([...guarded.querySelector("#publish-privacy").options].map(o => o.value), ["private","unlisted"]);
assert.equal(guarded.querySelector("#publish-privacy").value, "private");
guarded.remove();
globalThis.fetch = priorPublishFetch;
console.log("Publish panel disabled state, preview, typed confirmation, results and retry passed");

// Theme icon toggle: no dropdown, click toggles light/dark, choice persists, OS prefs respected.
assert.equal($("#theme-select"), null);
const themeToggle = $("#theme-toggle");
assert(themeToggle && themeToggle.tagName === "BUTTON");
assert(themeToggle.getAttribute("aria-label") && themeToggle.title);
assert.equal(themeToggle.parentElement.lastElementChild, themeToggle);
const themeOf = () => document.documentElement.dataset.theme;
const before = themeOf();
assert(["light", "dark"].includes(before));
assert.equal(themeToggle.getAttribute("aria-label"), before === "dark" ? "Switch to light theme" : "Switch to dark theme");
themeToggle.click();
const after = themeOf();
assert.notEqual(after, before);
assert.equal(window.localStorage.getItem("vlp-theme"), after);
assert.equal(themeToggle.getAttribute("aria-label"), after === "dark" ? "Switch to light theme" : "Switch to dark theme");
themeToggle.focus();
assert.equal(document.activeElement, themeToggle);
themeToggle.click();
assert.equal(themeOf(), before);
assert.equal(window.localStorage.getItem("vlp-theme"), before);

// Before-paint bootstrap (classic script in <head>) honours saved choice, OS scheme and OS contrast.
const boot = readFileSync("src/vlp/dashboard/static/js/theme-init.js", "utf8");
function bootTheme({saved = null, systemDark = false, moreContrast = false, forcedColors = false} = {}) {
  const root = {dataset: {}};
  const queries = {"(prefers-color-scheme: dark)": systemDark, "(prefers-contrast: more)": moreContrast,
    "(forced-colors: active)": forcedColors};
  new Function("document", "window", "localStorage", boot)({documentElement: root},
    {matchMedia: q => ({matches: Boolean(queries[q])})}, {getItem: () => saved});
  return root.dataset.theme;
}
assert.equal(bootTheme({systemDark: true}), "dark");
assert.equal(bootTheme({systemDark: false}), "light");
assert.equal(bootTheme({saved: "light", systemDark: true}), "light");
assert.equal(bootTheme({saved: "dark", systemDark: false}), "dark");
assert.equal(bootTheme({saved: "system", systemDark: true}), "dark");
assert.equal(bootTheme({saved: "dark", moreContrast: true}), "high-contrast");
assert.equal(bootTheme({saved: "light", forcedColors: true}), "high-contrast");
console.log("Theme icon toggle, persistence, OS default and automatic high contrast passed");

// Sprint 10.2I Examination Resource Library (#sources) UI checks
key("8");
await tick();
await tick();
assert.equal(location.hash, "#sources");
assert.equal($("#view-title").textContent, "Examination Resource Library");
assert.equal($$(".lib-tab").length, 12);
assert.equal($$(".lib-fields label").length, 15);
assert.equal($$(".lib-summary strong").map(n => n.textContent).join(","), "2,1,1,1");
assert.match($(".resource-library .lib-note").textContent, /Fetch 20261220-120000 · 1\/2 settled/);
assert(!/%/.test($(".lib-summary").textContent));

// Preview modal opens & closes cleanly
const firstItem = $$(".lib-item")[0];
firstItem.querySelector("button").click();
const dlg = $("dialog.library-preview");
assert(dlg && dlg.open);
assert.match(dlg.querySelector("img").getAttribute("src"), /\/api\/library\/preview\?id=combo123&page=1/);
dlg.querySelector(".bar button, .lib-bar button:last-child").click();
assert(!document.querySelector("dialog.library-preview"));

// Reclassify + Retry on failed staged item
const failedItem = $$(".lib-item")[1];
const buttons = [...failedItem.querySelectorAll("button")];
buttons.find(b => b.textContent === "Reclassify").click();
const editor = failedItem.querySelector(".lib-editor");
assert(!editor.hidden);
editor.querySelector("input").value = "msce-scholarship";
buttons.find(b => b.textContent === "Update preview").click();
await tick();
assert.equal(libraryActions.at(-1).url, "/api/sources/preview");
buttons.find(b => b.textContent === "Retry").click();
await tick();
assert.match(libraryActions.at(-1).url, /\/api\/sources\/process\/.*\/retry$/);
console.log("Examination Resource Library tabs, 15 filters, preview modal, reclassify and retry passed");

// Sprint 17 Slide Editor drawer & Curriculum Coverage panel UI checks
key("7");
await tick();
await tick();
plannerData.rows[0].lesson_exists = true;
key("1");
await tick();
key("7");
await tick();
await tick();
const covPanel = $(".planner-coverage-panel");
assert(covPanel, "Coverage panel should render in Planner sidebar");
covPanel.querySelector("button").click();
await tick();
await tick();
assert.match($(".planner-coverage-stats").textContent, /Total: 3 · Ready: 2 · Needs work: 1/);
const editSlideBtn = $$(".planner-edit-slides")[0];
assert(editSlideBtn, "Edit slides button should render for existing lesson row");
editSlideBtn.click();
await tick();
await tick();
const editorDlg = $("dialog.slide-editor-dialog");
assert(editorDlg && editorDlg.open, "Slide editor dialog should open");
const editorCss = readFileSync("src/vlp/dashboard/static/css/base.css", "utf8");
assert.match(editorCss, /\.slide-editor-dialog \{[^}]*background: var\(--bg-elevated\)/, "Slide editor dialog must use an opaque theme background");
assert.match(editorCss, /\.slide-editor-dialog::backdrop \{[^}]*background:/, "Slide editor backdrop should dim the page behind it");
const headerBtns = [...editorDlg.querySelectorAll(".slide-editor-header-actions button")];
assert(headerBtns.find(b => /Approve/.test(b.textContent)).disabled, "Approve must stay disabled");
assert(headerBtns.find(b => /Signoff/.test(b.textContent)).disabled, "Signoff must stay disabled");
editorDlg.querySelector("input[name=title]").value = "नवीन शीर्षक";
[...editorDlg.querySelectorAll(".slide-editor-save-row button")].find(b => b.textContent === "Save & update video").click();
await tick();
await tick();
const editCall = v2EditorCalls.find(c => c.url === "/api/v2/editor/slide/edit");
assert(editCall && editCall.body.rerender === true && editCall.body.patch.title === "नवीन शीर्षक");
assert.match(editorDlg.querySelector(".slide-editor-status").textContent, /Updated 1 changed slide/);
[...editorDlg.querySelectorAll(".slide-editor-qa-buttons button")].find(b => b.textContent === "Simplify text").click();
await tick();
await tick();
assert(v2EditorCalls.some(c => c.url === "/api/v2/editor/slide/quick-action" && c.body.action_id === "simplify_text"));
// Edit slides POSTs must send the dashboard token the server checks (X-VLP-Token), not X-CSRF-Token.
const editorPosts = v2EditorCalls.filter(c => c.method === "POST");
assert(editorPosts.some(c => c.url === "/api/v2/editor/slide/edit"));
assert(editorPosts.some(c => c.url === "/api/v2/editor/slide/quick-action"));
for (const call of editorPosts) {
  const headers = new Map(Object.entries(call.headers || {}).map(([k, v]) => [k.toLowerCase(), v]));
  assert.equal(headers.get("x-vlp-token"), "test-token", `${call.url} must send X-VLP-Token`);
  assert(!headers.has("x-csrf-token"), `${call.url} must not send X-CSRF-Token`);
}
const qaButtons = () => [...editorDlg.querySelectorAll(".slide-editor-qa-buttons button")];
const diagramBtn = qaButtons().find(b => b.textContent === "Request Original Diagram");
assert(diagramBtn.disabled, "Unavailable quick action must be disabled");
assert.match(diagramBtn.title, /blocked or unverified/);
const layoutSelect = editorDlg.querySelector("select.slide-editor-qa-layout");
assert(layoutSelect, "Switch Approved Layout needs a layout choice");
assert.deepEqual([...layoutSelect.options].map(o => o.value), ["", "concept_split", "worked_example_steps"]);
const quickActionCount = () => v2EditorCalls.filter(c => c.url === "/api/v2/editor/slide/quick-action").length;
const beforeLayout = quickActionCount();
qaButtons().find(b => b.textContent === "Switch Approved Layout").click();
await tick();
assert.equal(quickActionCount(), beforeLayout, "Switch Approved Layout must not post without a chosen layout");
assert.match(editorDlg.querySelector(".slide-editor-status").textContent, /Choose an approved layout/);
layoutSelect.value = "worked_example_steps";
qaButtons().find(b => b.textContent === "Switch Approved Layout").click();
await tick();
await tick();
const layoutCall = v2EditorCalls.filter(c => c.url === "/api/v2/editor/slide/quick-action").at(-1);
assert.equal(quickActionCount(), beforeLayout + 1);
assert.equal(layoutCall.body.action_id, "switch_constrained_layout");
assert.deepEqual(layoutCall.body.payload, {layout_family: "worked_example_steps"});
assert.equal(new Map(Object.entries(layoutCall.headers).map(([k, v]) => [k.toLowerCase(), v])).get("x-vlp-token"), "test-token");
headerBtns.find(b => b.textContent === "Close").click();
console.log("Sprint 17 Slide Editor drawer, quick actions, dirty-chunk rerender, and Coverage panel passed");

// YouTube-style playback speed on every dashboard video player.
{
  const expectedOptions = ["0.25x","0.5x","0.75x","Normal (1x)","1.25x","1.5x","1.75x","2x"];
  const expectedValues = ["0.25","0.5","0.75","1","1.25","1.5","1.75","2"];
  const optionsOf = select => [...select.options].map(o => o.textContent);
  const valuesOf = select => [...select.options].map(o => o.value);
  const checkSpeed = (video, rate) => {
    assert(video, "video player should exist");
    assert.equal(video.playbackRate, rate);
    assert.equal(video.defaultPlaybackRate, rate);
    assert.equal(video.preservesPitch, true);
  };

  // Start from the default: Normal (1x), stored choice cleared.
  localStorage.removeItem("vlp.ui.speed");
  $('.nav-item[data-view="approval"]').click();
  await tick(); await tick();
  const speed = $("#speed");
  assert(speed, "Approval player should have a Playback speed selector");
  assert.deepEqual(optionsOf(speed), expectedOptions);
  assert.deepEqual(valuesOf(speed), expectedValues);
  assert.equal(speed.value, "1");
  assert.match(speed.closest("label").textContent, /Playback speed/);
  checkSpeed($("video"), 1);

  // Earlier media check left 1.5 selected; set 1.25 explicitly and verify every property.
  change("#speed", "1.25");
  checkSpeed($("video"), 1.25);
  assert.equal(localStorage.getItem("vlp.ui.speed"), "1.25");

  // Switching to another episode creates a new player that keeps the chosen speed.
  const beforeSwitch = $("video");
  const episodeBefore = $("#media-select").value;
  ($("#next-episode").disabled ? $("#prev-episode") : $("#next-episode")).click();
  await tick(); await tick();
  const switched = $("video");
  assert.notEqual($("#media-select").value, episodeBefore, "episode should change");
  assert.notEqual(switched, beforeSwitch, "switching episodes should create a new player");
  switched.dispatchEvent(new Event("loadedmetadata"));
  checkSpeed(switched, 1.25);
  assert.equal($("#speed").value, "1.25");

  // A browser reset back to 1x (for example after reloading the source) is corrected.
  switched.playbackRate = 1;
  switched.dispatchEvent(new Event("ratechange"));
  checkSpeed(switched, 1.25);
  switched.defaultPlaybackRate = 1;
  switched.playbackRate = 1;
  switched.dispatchEvent(new Event("loadedmetadata"));
  switched.dispatchEvent(new Event("play"));
  checkSpeed(switched, 1.25);
  assert.equal($("#speed").value, "1.25");

  // Slow motion and the fastest option both work and keep pitch.
  change("#speed", "0.25");
  checkSpeed($("video"), 0.25);
  change("#speed", "2");
  checkSpeed($("video"), 2);

  // Slide timeline stays tied to media time, not wall-clock timers, so speed cannot desync it.
  $("video").dispatchEvent(new Event("loadedmetadata"));
  $(".timeline-step:last-child").click();
  assert.equal($("video").currentTime, 17);

  // Chunks QA player has the same YouTube-style control and shares the saved speed.
  $('.nav-item[data-view="chunks"]').click();
  await tick(); await tick();
  const chunkVideo = $(".inspector video");
  const chunkSpeed = $(".inspector .playback-speed-select");
  assert(chunkVideo && chunkSpeed, "Chunks player should have a Playback speed selector");
  assert.deepEqual(optionsOf(chunkSpeed), expectedOptions);
  assert.equal(chunkSpeed.value, "2");
  chunkVideo.dispatchEvent(new Event("loadedmetadata"));
  checkSpeed(chunkVideo, 2);
  chunkSpeed.value = "0.75";
  chunkSpeed.dispatchEvent(new Event("change", {bubbles:true}));
  checkSpeed(chunkVideo, 0.75);
  assert.equal(localStorage.getItem("vlp.ui.speed"), "0.75");

  // Changing the Chunks episode rebuilds its player with the saved speed.
  const chunkSelect = document.querySelector("select[aria-label='Rendered episode']");
  assert(chunkSelect && chunkSelect.options.length > 1);
  {
    const chunkBefore = $(".inspector video");
    chunkSelect.selectedIndex = chunkSelect.selectedIndex === 0 ? 1 : 0;
    chunkSelect.dispatchEvent(new Event("change", {bubbles:true}));
    await tick(); await tick();
    const rebuilt = $(".inspector video");
    assert.notEqual(rebuilt, chunkBefore, "changing the Chunks episode should rebuild its player");
    rebuilt.dispatchEvent(new Event("loadedmetadata"));
    checkSpeed(rebuilt, 0.75);
    assert.equal($(".inspector .playback-speed-select").value, "0.75");
  }

  // Back on the Approval player, the speed chosen in Chunks QA carries over.
  $('.nav-item[data-view="approval"]').click();
  await tick(); await tick();
  assert.equal($("#speed").value, "0.75");
  checkSpeed($("video"), 0.75);

  // Approve and Signoff stay disabled.
  assert($$("aside button").filter(b => /^(Signoff|Approve)/.test(b.textContent)).every(b => b.disabled));

  change("#speed", "1");
  assert.equal(localStorage.getItem("vlp.ui.speed"), "1");
  console.log("YouTube-style playback speed on Approval and Chunks players, pitch kept, speed kept across video switches passed");
}

await window.happyDOM.abort();
process.exit(0);
