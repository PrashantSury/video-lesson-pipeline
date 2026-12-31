// Dashboard UI checks for Milestone 1 Step G: Guided Prep Workspace + Bulk Prep.
import assert from "node:assert/strict";
import { Window } from "../output/phase6-checks/node_modules/happy-dom/lib/index.js";

const window = new Window();
globalThis.window = window;
globalThis.document = window.document;
globalThis.Option ??= function Option(label, value) {
  const option = document.createElement("option");
  option.textContent = label;
  option.value = value;
  return option;
};

const {
  renderStepBar,
  statusBadge,
  lookupFieldStatus,
  renderHumanGateCard,
  renderObjectiveDetail,
  renderBulkSummary,
} = await import("../src/vlp/dashboard/static/js/prep.js");
const { parseRoute } = await import("../src/vlp/dashboard/static/js/navigation.js");

// 1. Guided 7-step flow
const steps = renderStepBar("review_missing");
assert.equal(steps.querySelectorAll(".prep-step").length, 7);
assert.equal(steps.querySelector("[aria-current=step]").dataset.step, "review_missing");

// 2. All 9 field statuses render plain-English badges
for (const st of [
  "SOURCE_EXTRACTED", "VERIFIED", "DETERMINISTICALLY_PREPARED", "TEACHER_SUPPLIED",
  "TEACHER_REVIEWED", "NEEDS_REVIEW", "MISSING", "CONFLICTING", "NOT_APPLICABLE",
]) {
  const b = statusBadge(st);
  assert.equal(b.dataset.fieldStatus, st);
  assert(b.textContent.trim().length > 0);
}

// 3. Signoff and Approve buttons stay disabled
const gate = renderHumanGateCard();
assert.equal(gate.querySelector("#prep-signoff-btn").disabled, true);
assert.equal(gate.querySelector("#prep-approve-btn").disabled, true);

// 4. Blocked objective disables Make video button & shows missing checklist
let submittedPayload = null;
const detail = renderObjectiveDetail({
  series: "class4-marathi",
  series_title: "Class 4 Marathi Scholarship",
  exam: "MSCE Scholarship",
  paper: "Paper 1",
  subject: "Marathi",
  episode_id: "st-2-2",
  objective_id: "2.2",
  topic_title: "विरुद्धार्थी शब्द",
  guided_step: "review_missing",
  render_eligible: false,
  video_status: {state: "planned", video_exists: false},
  sources: [{kind: "syllabus", label: "Syllabus", status: "AVAILABLE", verified: true, files: ["syllabus.pdf"]}],
  missing_report: [{field: "concept.explanation", status: "MISSING", reason: "Concept explanation is missing."}],
  mapped_questions: [{question: "Q8", answer: 3, answer_status: "VERIFIED", paper_ref: "2026-A"}],
  field_statuses: {"concept.explanation": "MISSING"},
  template: {concept: {explanation: "MISSING"}, examples: {items: [], explanation: "MISSING"}, common_mistake: {explanation: "MISSING"}, mcqs: []},
}, {
  onSaveEdits(payload) { submittedPayload = payload; },
});

assert.equal(detail.querySelector("#prep-run-video").disabled, true);
assert.equal(detail.querySelector("#prep-signoff-btn").disabled, true);
assert.equal(detail.querySelector("#prep-approve-btn").disabled, true);
assert(detail.querySelector("#prep-missing-report").textContent.includes("Concept explanation is missing."));
assert(detail.querySelector("#prep-mapped-questions").textContent.includes("Option 3"));

// Inline edit form lives inside collapsible Advanced Content Editor and submits plain text fields
assert(detail.querySelector("#prep-advanced-editor") !== null);
assert.equal(detail.querySelector("#prep-advanced-editor").tagName, "DETAILS");
assert.equal(lookupFieldStatus({"mcqs.0.method": "TEACHER_REVIEWED"}, "mcqs[1].method"), "TEACHER_REVIEWED");
assert.equal(lookupFieldStatus({"mcqs[1].why_right": "VERIFIED"}, "mcqs.0.why_right"), "VERIFIED");
detail.querySelector("#prep-field-concept_explanation").value = "उलट अर्थाचे शब्द.";
detail.querySelector("#prep-save-to-bank").checked = true;
detail.querySelector("#prep-edit-form").dispatchEvent(new window.Event("submit", {cancelable: true}));
assert(submittedPayload !== null);
assert.equal(submittedPayload.edits["concept.explanation"], "उलट अर्थाचे शब्द.");
assert.equal(submittedPayload.save_to_bank, true);

// 5. Render-eligible objective enables Make video button while keeping Approve/Signoff disabled
const readyDetail = renderObjectiveDetail({
  series: "class4-marathi", episode_id: "st-2-2", objective_id: "2.2", topic_title: "विरुद्धार्थी शब्द",
  guided_step: "make_video", render_eligible: true, video_status: {state: "scripted", video_exists: false},
  sources: [], missing_report: [], mapped_questions: [], field_statuses: {}, template: {},
});
assert.equal(readyDetail.querySelector("#prep-run-video").disabled, false);
assert.equal(readyDetail.querySelector("#prep-signoff-btn").disabled, true);
assert.equal(readyDetail.querySelector("#prep-approve-btn").disabled, true);

// 6. Bulk prep summary renders all counts and non-auto-render notice
const bulk = renderBulkSummary({
  total_objectives: 28, prepared: 28, render_ready: 5, needs_review: 23,
  missing_sources: 4, missing_explanations: 20, conflicting_keys: 1, failed: 0,
  items: [{episode_id: "st-2-2", objective_id: "2.2", render_eligible: false}],
});
assert(bulk.textContent.includes("Blocked objectives are never rendered automatically."));
assert(bulk.textContent.includes("28"));
assert(bulk.textContent.includes("2.2"));

// 7. Navigation routes for #prep and #batch/prep
assert.deepEqual(parseRoute("#prep"), {view: "prep", key: ""});
assert.deepEqual(parseRoute("#batch/prep"), {view: "batch", key: "prep"});

console.log("dashboard M1 prep UI checks passed");
