// Dashboard UI check for Task 3: grouped videos and automatic series wording.
import assert from "node:assert/strict";
import { Window } from "/workspace/video-lesson-pipeline/output/phase6-checks/node_modules/happy-dom/lib/index.js";

const window = new Window();
globalThis.window = window;
globalThis.document = window.document;

const { groupedVideosPanel } = await import("../src/vlp/dashboard/static/js/planner.js");
const { startHere } = await import("../src/vlp/dashboard/static/js/setup.js");

const data = {
  grouped_videos: {
    hierarchy: ["msce-scholarship", "class-4", "paper-1", "marathi"],
    exam_label: "MSCE Scholarship", class_label: "Class 4", paper_label: "Paper 1", subject_label: "Marathi",
    syllabus_topics: [
      {unit: "शब्दसंपत्ती", unit_weight: 40, subtopics: [
        {id: "2.2", objective: "विरुद्धार्थी शब्द", stage: "Uncovered", videos: []},
      ]},
      {unit: "कार्यात्मक व्याकरण", unit_weight: 32, subtopics: [
        {id: "3.1", objective: "वर्णमाला", stage: "Generated", videos: [{episode: "st-3-1", display_status: "Generated"}]},
      ]},
    ],
    unmapped_videos: [{episode: "lesson-0201", topic: "2. श्रावण महिन्यात (कविता)"}],
    source_files: {textbooks: [{label: "Balbharati Marathi", files: ["401060001.pdf"]}],
      exam_files: [{kind: "Syllabus", name: "pse-std4-marathi-medium-first-language-syllabus.pdf"}]},
  },
};
const panel = groupedVideosPanel(data);
assert.equal(panel.id, "planner-grouped-videos");
const text = panel.textContent;
for (const want of ["MSCE Scholarship › Class 4 › Paper 1 › Marathi", "2 sub-topics", "शब्दसंपत्ती · 40%",
  "2.2 विरुद्धार्थी शब्द", "st-3-1 (Generated)", "lesson-0201", "Source files", "401060001.pdf",
  "pse-std4-marathi-medium-first-language-syllabus.pdf"]) {
  assert(text.includes(want), "missing: " + want + "\n" + text);
}
assert.equal(groupedVideosPanel({}), null);

const start = startHere({series: "class4-scholarship-marathi", lessonCount: 35, syllabusSubtopics: 28,
  onCreated() {}, onAdd() {}});
assert(start.textContent.includes("created automatically from the sources folder"));
assert(start.textContent.includes("one lesson for each of the 28 official syllabus sub-topics"));
assert.equal(start.querySelector("#planner-new-series").textContent, "Add another series");
const plain = startHere({series: "example", lessonCount: 1, onCreated() {}, onAdd() {}});
assert.equal(plain.querySelector("#planner-new-series").textContent, "New series");
console.log("dashboard six-tasks UI checks passed");
