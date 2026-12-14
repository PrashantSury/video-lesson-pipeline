# Provider contract

Retain ScriptProvider.generate(instructions, brief) returning a dictionary for full plans or lessons. Pipeline owns validation and save. The hybrid adapter starts from a validated template and sends only the minimum necessary fields.

The [Python interface](../../../src/vlp/script/contract.py) defines Request, Phrase, Adapter, Patch and ProviderFailure. The caller computes input_hash with sha256_json on the original slide. In the examples below replace "example" with the actual lowercase SHA-256 digest.

```json
{"task":"marathi_narration","slide_id":"q1","language":"mr","input_hash":"example","phrases":[{"cue":"q","text":"Read the question."}]}
```

```json
{"slide_id":"q1","input_hash":"example","phrases":[{"cue":"q","text":"प्रश्न वाचा."}]}
```

For creative_explanation use question, correct_text and why instead of phrases. Provide the verified option text and use an empty string for an absent explanation. The reply must contain only slide_id, input_hash and why.

Call enrich(adapter, request) to validate decoded JSON. The adapter receives a fresh payload dictionary. It returns decoded data or raises ProviderFailure with a safe code. Call check_current(patch, slide) again before applying any changes. Neither function writes a lesson.

Only replace spoken text for existing cues or the requested explanation field (why). Keep IDs, sequence, timers, style, citations, answer, option order, chapter and figure data immutable. The interface checks field shape, exact cue order, hashes, basic script presence and Marathi digit restrictions. Script checks alone cannot establish language fluency or factual accuracy. P2-08 covers integration with lesson validation. Semantic correctness still requires human review.

Direct codex and ollama modes use the full existing lesson or plan contract. Validate against the supplied plan, sources and keys before saving. Track actual provider, model and task per generated field alongside generated_by. Never label generated text human.

Adapters return data or a [typed failure](ERROR_CODES.md). They have no write or approval authority. Check availability separately from generation. Never parse credentials or infer account balance from prompt text.
