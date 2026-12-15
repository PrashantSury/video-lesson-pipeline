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
let plannerData = {
  series:"example", series_options:["example"], revision:"r1", available_count:1, total_count:1,
  suggested_prefix:"ex", suggested_ids:Array.from({length:32}, (_,i)=>`ex${String(i+2).padStart(2,"0")}`),
  reserved_ids:["ex01"], source_readiness:"ready",
  rows:[{position:1,episode:"ex01",topic:"<img src=x onerror=alert(1)>",status:"Available",
    display_status:"Ready to render",source_readiness:"ready",next_action:"Render the lesson",
    run_id:null,can_move_up:false,can_move_down:false}],
  recent_runs:[]
};
globalThis.fetch = async (url, options = {}) => {
  paths.push(url);
  let data;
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
    } else {
      data = {run_id:"run-123"};
      generationJobs = [{
        id:"run-123", type:"workflow", stage:"render", action:"pipeline", status:"running",
        progress:0, preview_only:true,
        results:[{episode:"ex01",stage:"render",status:"running"}]
      }];
    }
  }
  else throw Error(url);
  return {ok:true,json:async()=>data,text:async()=>JSON.stringify(data)};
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
$("#planner-start").dispatchEvent(new Event("submit",{bubbles:true,cancelable:true}));
await tick();
assert(plannerChanges.some(change => change.get("action") === "start"));
assert.match($(".planner-message").textContent,/run-123 started/);
assert($(".planner-generation-job").textContent.includes("Silent preview only"));
assert.equal($(".planner-generation-job a").getAttribute("href"),"/?run=run-123");
assert(scheduled.some(item => item.delay === 30000));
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
await window.happyDOM.abort();
