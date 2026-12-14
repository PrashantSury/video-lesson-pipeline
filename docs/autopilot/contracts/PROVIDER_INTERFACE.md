# Provider contract

Retain ScriptProvider.generate(instructions, brief) returning a dictionary for full plans or lessons. Pipeline owns validation and save. The hybrid adapter starts from a validated template and sends only the minimum necessary fields.

Example proposed enrichment exchange

```json
{"task":"marathi_narration","slide_id":"q1","language":"mr","input_hash":"example","phrases":[{"cue":"q","text":"Read the question."}]}
```

```json
{"slide_id":"q1","input_hash":"example","phrases":[{"cue":"q","text":"प्रश्न वाचा."}]}
```

Only replace spoken text for existing cues or the requested explanation field (why). Keep IDs, sequence, timers, style, citations, answer, option order, chapter and figure data immutable. Reject extra keys, duplicate cues, wrong hashes, invalid language or changed source facts. Semantic correctness still requires human review.

Direct codex and ollama modes use the full existing lesson or plan contract. Validate against the supplied plan, sources and keys before saving. Track actual provider, model and task per generated field alongside generated_by. Never label generated text human.

Adapters return data or a [typed failure](ERROR_CODES.md). They have no write or approval authority. Check availability separately from generation. Never parse credentials or infer account balance from prompt text.
