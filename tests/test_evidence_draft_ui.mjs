// Self-contained Node UI checks for passage evidence drafting in Lesson Prep.
import assert from "node:assert/strict";

class ClassList {
  constructor(el) { this.el = el; }
  _parts() { return String(this.el.className || "").split(/\s+/).filter(Boolean); }
  contains(name) { return this._parts().includes(name); }
  add(name) { if (!this.contains(name)) this.el.className = [...this._parts(), name].join(" "); }
}

class MockElement {
  constructor(tag) {
    this.tagName = String(tag).toUpperCase();
    this.children = [];
    this.attributes = {};
    this.dataset = {};
    this.className = "";
    this.id = "";
    this.type = "";
    this.value = "";
    this.textContent = "";
    this.disabled = false;
    this.hidden = false;
    this.checked = false;
    this.options = [];
    this.listeners = {};
    this.classList = new ClassList(this);
  }
  prepend(...nodes) { this.children.unshift(...nodes); }
  append(...nodes) {
    for (const n of nodes) {
      if (n == null) continue;
      this.children.push(typeof n === "string" ? { textContent: n, children: [], attributes: {}, dataset: {} } : n);
    }
  }
  replaceChildren(...nodes) { this.children = []; this.append(...nodes); }
  add(option) { this.options.push(option); if (this.options.length === 1) this.value = option.value; this.append(option); }
  setAttribute(k, v) { this.attributes[k] = String(v); }
  addEventListener(type, fn) { (this.listeners[type] ||= []).push(fn); }
  dispatchEvent(ev) {
    for (const fn of this.listeners[ev.type] || []) fn(ev);
  }
  get allText() {
    const parts = [this.textContent || ""];
    for (const c of this.children) {
      parts.push(c instanceof MockElement ? c.allText : (c.textContent || ""));
    }
    return parts.join(" ");
  }
  find(pred) {
    if (pred(this)) return this;
    for (const c of this.children) {
      if (c instanceof MockElement) {
        const hit = c.find(pred);
        if (hit) return hit;
      }
    }
    return null;
  }
  querySelector(sel) {
    if (sel.startsWith("#")) {
      const id = sel.slice(1);
      return this.find(e => e.id === id);
    }
    if (sel.startsWith(".")) {
      const cls = sel.slice(1);
      return this.find(e => e.classList.contains(cls));
    }
    return null;
  }
}

globalThis.Option = function Option(text, value) {
  const o = new MockElement("option");
  o.textContent = text;
  o.value = value ?? text;
  return o;
};
globalThis.window = {
  confirm: () => true,
  Event: class Event { constructor(type) { this.type = type; } preventDefault() {} },
};
globalThis.document = {
  createElement: tag => new MockElement(tag),
  createTextNode: text => ({ textContent: String(text), children: [], attributes: {}, dataset: {} }),
};
globalThis.localStorage = { getItem: () => "", setItem: () => {} };
globalThis.fetch = async () => ({
  ok: true,
  json: async () => ({
    ollama: { available: true, models: ["qwen2.5:7b"], recommended_model: "qwen2.5:7b" },
    cloud: { providers: { gemini: { configured: true }, groq: { configured: false } } },
  }),
});

const { renderObjectiveDetail, renderOllamaControls } = await import("../src/vlp/dashboard/static/js/prep.js");

const flush = () => new Promise(resolve => setTimeout(resolve, 10));

// 1. No passage MCQs keeps #prep-evidence-draft disabled.
const noPassage = renderOllamaControls({ template: { mcqs: [{ q: "Plain MCQ" }] } });
await flush();
const disabledBtn = noPassage.querySelector("#prep-evidence-draft");
assert(disabledBtn !== null, "Expected #prep-evidence-draft button");
assert.equal(disabledBtn.disabled, true);

// 2. Passage MCQ enables #prep-evidence-draft and invokes handler with selected provider/model.
let draftChoice = null;
const withPassage = renderOllamaControls(
  {
    template: {
      mcqs: [{ q: "उताऱ्यानुसार कोणते विधान चुकीचे?", supporting_passage: "पिल्लू आधीच बरे झाले." }],
    },
  },
  { onEvidenceDraft(choice) { draftChoice = choice; } },
);
await flush();
const enabledBtn = withPassage.querySelector("#prep-evidence-draft");
await withPassage.find(e => e.textContent === "Check AI providers").onclick();
assert.equal(enabledBtn.disabled, false);
enabledBtn.onclick();
assert(draftChoice !== null);
assert(draftChoice.provider);

// 3. Mapped questions card shows evidence_quote + draft metadata + NEEDS_REVIEW badge, and editor exposes evidence_quote.
let edited = null;
const detail = renderObjectiveDetail(
  {
    series: "class4-marathi",
    episode_id: "st-2-2",
    objective_id: "2.2",
    topic_title: "उतारा आकलन",
    guided_step: "review_missing",
    render_eligible: false,
    video_status: { state: "planned", video_exists: false },
    sources: [],
    missing_report: [],
    mapped_questions: [{ question: "कोणते विधान चुकीचे?", options: ["अ", "ब", "क"], answer: 3, answer_status: "VERIFIED" }],
    field_statuses: { "mcqs.0.answer": "VERIFIED", "mcqs.0.evidence_quote": "NEEDS_REVIEW" },
    template: {
      mcqs: [{
        q: "कोणते विधान चुकीचे?",
        options: ["अ", "ब", "क"],
        answer: 3,
        supporting_passage: "पिल्लू आधीच बरे झाले. नंतर डाळ दिली.",
        evidence_quote: "पिल्लू आधीच बरे झाले. नंतर डाळ दिली.",
        evidence_draft: {
          provider: "gemini",
          model: "gemini-flash-lite-latest",
          line_ids: ["L1", "L2"],
          visual_type: "evidence_with_distractor",
          teaching_explanation: "पिल्लू डाळ देण्याआधीच बरे झाले.",
          cached: true,
          needs_review: true,
        },
      }],
    },
  },
  { onSaveEdits(payload) { edited = payload; } },
);

const evBox = detail.querySelector(".prep-evidence-box");
assert(evBox !== null, "Expected .prep-evidence-box inside mapped questions card");
const evText = evBox.allText;
assert(evText.includes("पिल्लू आधीच बरे झाले"));
assert(evText.includes("L1, L2"));
assert(evText.includes("evidence_with_distractor"));
assert(evText.includes("gemini"));
assert(evText.includes("cached"));
assert(detail.querySelector("#prep-signoff-btn").disabled === true);
assert(detail.querySelector("#prep-approve-btn").disabled === true);

const quoteInput = detail.querySelector("#prep-field-mcqs_1__evidence_quote");
assert(quoteInput !== null, "Expected editable evidence_quote field in Advanced Content Editor");
quoteInput.value = "पिल्लू आधीच बरे झाले";
detail.querySelector("#prep-edit-form").dispatchEvent(new window.Event("submit"));
assert.equal(edited.edits["mcqs[1].evidence_quote"], "पिल्लू आधीच बरे झाले");

console.log("evidence draft UI checks passed");
