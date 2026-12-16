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

const window = new Window({url:"http://127.0.0.1/ui/", settings:{
  disableJavaScriptFileLoading:true, disableCSSFileLoading:true, disableIframePageLoading:true,
  disableJavaScriptEvaluation:true
}});
const { document } = window;
for (const name of ["window","document","location","history","localStorage","Event","Image","Option"]) {
  globalThis[name] = window[name];
}
const scheduled = [];
window.setTimeout = (callback, delay) => (scheduled.push({callback, delay}), scheduled.length);
window.clearTimeout = () => {};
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
let publishJobs = [];
const publishPosts = [];
let plannerData = {
  series:"example", series_options:["example"], revision:"r1", available_count:1, total_count:1,
  suggested_prefix:"ex", suggested_ids:Array.from({length:32}, (_,i)=>`ex${String(i+2).padStart(2,"0")}`),
  reserved_ids:["ex01"], source_readiness:"ready",
  rows:[{position:1,episode:"ex01",topic:"<img src=x onerror=alert(1)>",status:"Available",
    display_status:"Ready to render",source_readiness:"ready",next_action:"Render the lesson",
    run_id:null,can_move_up:false,can_move_down:false,can_move_draft:true,
    form:{title:"",hook:"",heading:"",points:[],question:"",options:[],answer:null,why:"",
      recap_heading:"",recap_points:[]}}],
  recent_runs:[]
};
globalThis.fetch = async (url, options = {}) => {
  paths.push(url);
  let data;
  let status = 200;
  if (url === "/api/snapshot") data = {episodes:episodes.slice(0, 360).map((ep,i)=>({...ep,preview:i%12===9}))};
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
      data = {error:"Publishing is disabled. Restart the dashboard with `vlp autopilot dashboard --enable-publish`.",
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
  else if (url.startsWith("/api/planner?")) data = plannerData;
  else if (url === "/api/planner" && options.method === "POST") {
    const form = new URLSearchParams(options.body);
    plannerChanges.push(form);
    if (form.get("action") === "add_many") {
      const ids = JSON.parse(form.get("ids"));
      const topics = form.get("topics").split("\n");
      plannerData = {...plannerData, revision:"r2", available_count:2, total_count:2,
        rows:[...plannerData.rows, {position:2,episode:ids[0],topic:topics[0],
          status:"Needs input",display_status:"Needs lesson",source_readiness:"ready",
          next_action:"Create or add a lesson",run_id:null,can_move_up:true,can_move_down:false}]};
      data = {plan:plannerData};
    } else if (form.get("action") === "pause") {
      data = {plan:plannerData};
    } else if (form.get("action") === "check_lesson") {
      data = {plan:plannerData, result:{episode:form.get("episode"), ok:false, notes:[],
        problems:["Opening: the spoken text has digits (“2”). Write numbers as words."]}};
    } else if (form.get("action") === "save_lesson") {
      data = {plan:plannerData, result:{episode:form.get("episode"), finished:false, missing:["Recap points"],
        warnings:[], message:"Saved. ex01 is still a draft until every part is filled in."}};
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
key("6");
await tick();
assert($(".planner-view"));
assert($("#planner-source-files"));
assert($(".planner-source-row").textContent.includes("paper.pdf"));
assert($(".source-rights").textContent.includes("Sample rights"));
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
assert($(".planner-generation-job").textContent.includes("content/lessons/example/ex02.json"));
assert.equal($("#planner-voice").value,"edge");
assert.equal($("#planner-start button").disabled,false);
$("#planner-start").dispatchEvent(new Event("submit",{bubbles:true,cancelable:true}));
await tick();
const runChange = plannerChanges.find(change => change.get("action") === "run_selected");
assert(runChange);
assert.deepEqual(JSON.parse(runChange.get("episodes")),["ex02"]);
assert.equal(runChange.get("voice"),"edge");
assert.match($(".planner-message").textContent,/run-123 started/);
assert.match($(".planner-message").textContent,/Not started: Needs content: ex09/);
assert(!$(".planner-generation-job").textContent.includes("Silent preview only"));
assert($(".planner-generation-job").textContent.includes("ex01: Rendering the video · working"));
assert($(".planner-generation-job").textContent.includes("ex02: Building the lesson · needs you"));
assert($(".planner-generation-job").textContent.includes("Needs content: ex02"));
assert(!$(".planner-generation-job").textContent.includes("DRAFT"));
assert.equal($(".planner-generation-job a").getAttribute("href"),"/?run=run-123");
assert(scheduled.some(item => item.delay === 30000));
assert(scheduled.some(item => item.delay === 5000));
$(".planner-generation-job .planner-continue").click();
await tick();
assert.equal(plannerChanges.at(-1).get("action"),"continue");
assert.equal(plannerChanges.at(-1).get("run"),"run-123");
assert.match($(".planner-message").textContent,/run-123 continued/);
$(".planner-generation-job .planner-pause").click();
await tick();
assert.equal(plannerChanges.at(-1).get("action"),"pause");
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
$(".planner-finish").click();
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
const failedCard = $(".planner-generation-job");
assert.match(failedCard.textContent,/Build it from a template file · lesson · failed/);
assert.match(failedCard.textContent,/No template file for ex01/);
assert.match(failedCard.textContent,/Retrying will not help/);
assert(!failedCard.textContent.includes("TEMPLATE_MISSING"));
const blockedRetry = failedCard.querySelector("button");
assert(blockedRetry.disabled && blockedRetry.textContent === "Retry can't help yet");
assert.match($(".planner-approval").textContent,/Approval stays with you/);
const plannerModule = await import("../src/vlp/dashboard/static/js/planner.js");
assert.deepEqual(plannerModule.approvalSteps("s", [
  {episode:"a", display_status:"Needs approval"}, {episode:"b", display_status:"Ready to render"},
]), [{episode:"a", status:"Needs approval", commands:[
  'vlp signoff --series s a --by "Your name" --all', 'vlp approve --series s a --by "Your name"']}]);
assert.deepEqual(plannerModule.retryableEpisodes({results:[
  {episode:"a", status:"failed"}, {episode:"b", status:"failed", retry_note:"x"}, {episode:"c", status:"draft"},
]}), ["a"]);
console.log("Sprint 3 Planner form, Check lesson, move draft, retry notes and approval steps passed");
assert($("#planner-publish").classList.contains("publish-disabled"));
assert.equal($("#publish-preview-selected").disabled,true);
assert.equal($("#publish-preview-one").disabled,true);
assert.match($("#planner-publish .publish-state").textContent,/--enable-publish/);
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
assert.match(inPanel(".publish-state").textContent,/Select approved episodes/);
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
assert.equal(inPanel(".publish-command").textContent,"vlp upload --series example ex04 --privacy unlisted");
assert(!panel.textContent.includes("--abandon"));
assert(!panel.textContent.includes("--allow-public"));
const retryButton = inPanel(".publish-job button");
assert.equal(retryButton.textContent,"Retry eligible failed uploads");
retryButton.click();
await tick();
assert.equal(publishPosts[2].url,"/api/publish/retry");
assert.equal(publishPosts[2].form.get("job"),"b".repeat(32));
assert(inPanel("#publish-confirm"));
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

await window.happyDOM.abort();
