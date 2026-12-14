// Optional offline DOM harness. See docs/dashboard/TESTING.md for setup.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { Window } from "../output/phase6-checks/node_modules/happy-dom/lib/index.js";
import { boardPage } from "../src/vlp/dashboard/static/js/board.js";
import { parseRoute } from "../src/vlp/dashboard/static/js/navigation.js";

const episodes = Array.from({length: 1200}, (_, i) => ({
  series: i % 2 ? "math" : "language", id: "ex" + Math.floor(i / 2),
  topic: i % 4 === 1 ? "Addition" : "Reading", language: "mr",
  preview: true, state: i % 3 ? "qa_passed" : "rendered", open_review: i % 3
}));
const prefs = {series:"math", query:"ADDIT", stage:"rendered", page:99, size:25, sort:"topic"};
const page = boardPage(episodes, prefs);
assert.equal(page.total, 100);
assert.equal(page.page, 4);
assert.deepEqual(page.items, episodes.filter(ep => ep.topic === "Addition" && ep.state === "rendered").slice(-25));
for (const invalid of ["#invalid", "#approval/../secret", "#quota/x", "#chunks/series", "#approval/a/b/c"]) {
  assert.deepEqual(parseRoute(invalid), {view:"board", key:""});
}

const window = new Window({url:"http://127.0.0.1/ui/", settings:{
  disableJavaScriptFileLoading:true, disableCSSFileLoading:true, disableIframePageLoading:true,
  disableJavaScriptEvaluation:true
}});
const { document } = window;
for (const name of ["window","document","location","history","localStorage","Event","Image","Option"]) {
  globalThis[name] = window[name];
}
globalThis.Option ??= function Option(label,value) {
  const element = document.createElement("option");
  element.textContent = label;
  element.value = String(value);
  return element;
};
document.body.innerHTML = readFileSync("src/vlp/dashboard/static/index.html","utf8")
  .split("<body>")[1].split("</body>")[0].split("<script")[0];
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
globalThis.fetch = async url => {
  paths.push(url);
  let data;
  if (url === "/api/snapshot") data = {episodes:episodes.slice(0, 360).map((ep,i)=>({...ep,preview:i%12===9}))};
  else if (url.startsWith("/api/qa/")) data = {checks:[], review:[], warnings:[], status:"missing", layout:"unknown"};
  else if (url.startsWith("/api/chunks/")) data = {slides:[0,17].map(start => ({
    start, duration:17, status:"cached", flags:[], title:"Slide "+start
  }))};
  else if (url === "/api/quota") data = {rows:[]};
  else if (url === "/api/health") data = [];
  else throw Error(url);
  return {ok:true,json:async()=>data};
};
await import("../src/vlp/dashboard/static/js/app.js");
document.dispatchEvent(new Event("DOMContentLoaded"));console.log("Initialised");
await tick();
assert.equal($$("tbody tr").length,25);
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
assert(paths.every(url => url.startsWith("/api/")));
console.log("Board, navigation, media lifecycle, timeline, preferences and shortcuts passed");
await window.happyDOM.abort();
