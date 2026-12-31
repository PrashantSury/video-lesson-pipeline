// Planner "Videos by syllabus" card: Make video state and inline status/errors next to the buttons.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { Window } from "../output/phase6-checks/node_modules/happy-dom/lib/index.js";

const window = new Window({url: "http://127.0.0.1/ui/", settings: {
  disableJavaScriptFileLoading: true, disableCSSFileLoading: true, disableIframePageLoading: true,
}});
for (const name of ["window", "document", "location", "history", "localStorage", "Event", "Image", "Option"]) {
  globalThis[name] = window[name];
}
const { document } = window;
globalThis.Option ??= function Option(label, value) {
  const element = document.createElement("option");
  element.textContent = label;
  element.value = String(value);
  return element;
};
document.body.innerHTML = readFileSync("src/vlp/dashboard/static/index.html", "utf8")
  .split("<body>")[1].split("</body>")[0].split("<script")[0];
const csrf = document.createElement("meta");
csrf.name = "csrf-token";
csrf.content = "test-token";
document.head.append(csrf);
const tick = () => new Promise(r => setTimeout(r, 15));

const base = {
  series: "class4", series_options: ["class4"], revision: "r1", available_count: 1, total_count: 2,
  suggested_prefix: "st", suggested_ids: [], reserved_ids: [], source_readiness: "ready", recent_runs: [],
};
function syllabus(extra) {
  return {
    episode: "st-2-2", lesson_built: true, teacher_template: "templates/st-2-2.syllabus-lesson.json",
    default_template: "default", sources: [], missing_sources: [], missing_part_labels: [],
    render_blocked: false, can_build: true, build_label: "Rebuild syllabus lesson", build_action: "rebuild",
    can_make_video: true, video_reason: "", ...extra,
  };
}
function plan(videos) {
  const rows = videos.map((v, i) => ({
    position: i + 1, topic: v.episode, status: "Available", next_action: "", run_id: null,
    can_move_up: false, can_move_down: false, can_move_draft: false, can_edit_topic: true, ...v,
  }));
  return {
    ...base, rows,
    grouped_videos: {
      exam_label: "MSCE", class_label: "Class 4", paper_label: "Paper 1", subject_label: "Marathi",
      syllabus_topics: [{unit: "शब्दसंपत्ती", subtopics: rows.map(r => ({
        id: r.episode, objective: r.episode, stage: "Generated", videos: [r],
      }))}],
      unmapped_videos: [], source_files: {},
    },
  };
}
const qaVideo = {episode: "st-2-2", status: "qa_passed", display_status: "Needs approval", can_run: false,
  syllabus_lesson: syllabus({can_make_video: false,
    video_reason: "Already passed QA with a real voice. It is waiting for your review."})};
const readyVideo = {episode: "st-2-3", status: "Available", display_status: "Needs review", can_run: true,
  syllabus_lesson: syllabus({episode: "st-2-3"})};
// Old-style payload: backend still says can_make_video, but the row cannot run.
const staleVideo = {episode: "st-2-4", status: "qa_passed", display_status: "Needs approval", can_run: false,
  syllabus_lesson: syllabus({episode: "st-2-4"})};
const blockedVideo = {episode: "st-2-5", status: "Available", display_status: "Needs teacher explanation", can_run: false,
  syllabus_lesson: syllabus({episode: "st-2-5", render_blocked: true, can_make_video: false,
    video_reason: "Rendering is blocked: MISSING concept.explanation."})};

const plannerData = plan([qaVideo, readyVideo, staleVideo, blockedVideo]);
let plannerPost = null;
let generationPost = null;
const posts = [];
globalThis.fetch = async (url, options = {}) => {
  const reply = (status, data) => ({ok: status < 400, status, text: async () => JSON.stringify(data)});
  if (url.startsWith("/api/planner?")) {
    if (options.method === "POST") {
      posts.push(new URLSearchParams(options.body));
      return plannerPost();
    }
    return reply(200, plannerData);
  }
  if (url.startsWith("/api/jobs?")) return reply(200, {jobs: []});
  if (url === "/api/generation" && options.method === "POST") {
    posts.push(new URLSearchParams(options.body));
    return generationPost();
  }
  if (url.startsWith("/api/publish/status")) return reply(403, {error: "off"});
  return reply(200, {});
};

const { showPlanner } = await import("../src/vlp/dashboard/static/js/planner.js");
const host = document.createElement("div");
document.body.append(host);
await showPlanner(host, "class4");
await tick();

// The production table shares one inspector. Switch it just as a user would.
const card = episode => {
  const selector = '.planner-syllabus-lesson[data-episode="' + episode + '"]';
  if (!host.querySelector(selector)) host.querySelector('[aria-label="Inspect ' + episode + '"]').click();
  return host.querySelector(selector);
};
const makeBtn = episode => card(episode).querySelector(".planner-syllabus-video");
const note = episode => card(episode).querySelector(".planner-syllabus-video-note").textContent;
const inline = episode => card(episode).querySelector(".planner-syllabus-action-status");
assert(card("st-2-2"), "syllabus card rendered: " + host.textContent.slice(0, 300));

// 1. Needs approval: button disabled, reason shown, no "lesson is ready" hint.
assert.equal(makeBtn("st-2-2").disabled, true);
assert.match(note("st-2-2"), /Already passed QA with a real voice/);
assert(!note("st-2-2").includes("The lesson is ready"));
assert(!note("st-2-2").includes("missing teacher explanations"));
// Ready lesson keeps Make video enabled.
assert.equal(makeBtn("st-2-3").disabled, false);
assert.match(note("st-2-3"), /The lesson is ready/);
// Defensive: can_run false disables the button even if can_make_video is true, and shows the status.
assert.equal(makeBtn("st-2-4").disabled, true);
assert.match(note("st-2-4"), /Current status: Needs approval/);
// Blocked lesson keeps the rebuild hint.
assert.equal(makeBtn("st-2-5").disabled, true);
assert.match(note("st-2-5"), /Rendering is blocked/);
assert.match(note("st-2-5"), /press Rebuild syllabus lesson/);
assert(inline("st-2-2"), "inline status element exists beside the buttons");
assert.equal(inline("st-2-2").textContent, "");
console.log("Syllabus Make video button state checks passed");

// 2. Backend refusal (PlanError) shows inline next to the button and at the top.
plannerPost = () => ({ok: false, status: 400, text: async () => JSON.stringify({
  error: "Nothing was started. st-2-3 already passed QA with a real voice. It is waiting for your review."})});
makeBtn("st-2-3").click();
assert.match(inline("st-2-3").textContent, /Starting the video/);
await tick(); await tick();
assert.match(inline("st-2-3").textContent, /Nothing was started/);
assert.equal(inline("st-2-3").getAttribute("role"), "alert");
assert.match(host.querySelector(".planner-message").textContent, /Nothing was started/);
assert.equal(host.querySelector(".planner-message").getAttribute("role"), "alert");
assert.equal(posts.at(-1).get("action"), "run_selected");
assert.equal(posts.at(-1).get("episodes"), JSON.stringify(["st-2-3"]));

// Network error also shows inline.
plannerPost = () => { throw new Error("Failed to fetch"); };
makeBtn("st-2-3").click();
await tick(); await tick();
assert.equal(inline("st-2-3").textContent, "Failed to fetch");
assert.equal(inline("st-2-3").getAttribute("role"), "alert");

// Stale security token shows inline.
csrf.content = "__VLP_CSRF_TOKEN__";
makeBtn("st-2-3").click();
await tick(); await tick();
assert.match(inline("st-2-3").textContent, /security token/);
csrf.content = "test-token";
console.log("Syllabus Make video inline error checks passed");

// 3. Rebuild syllabus lesson errors and confirmations show inline too.
generationPost = () => ({ok: false, status: 409, text: async () => JSON.stringify({error: "This lesson is approved."})});
card("st-2-3").querySelector(".planner-syllabus-build").click();
await tick(); await tick();
assert.equal(inline("st-2-3").textContent, "This lesson is approved.");
assert.equal(inline("st-2-3").getAttribute("role"), "alert");
generationPost = () => ({ok: true, status: 200, text: async () => JSON.stringify({id: "g1", status: "queued"})});
card("st-2-3").querySelector(".planner-syllabus-build").click();
await tick(); await tick();
assert.match(inline("st-2-3").textContent, /^Started:/);
assert.equal(inline("st-2-3").getAttribute("role"), "status");
assert.equal(posts.at(-1).get("action"), "rebuild");
console.log("Syllabus rebuild inline status checks passed");
console.log("dashboard planner make-video UI checks passed");

await window.happyDOM.abort();
process.exit(0);
