"""Script providers: who writes the lesson JSON.

* manual (default): a person or an AI agent writes content/lessons/<series>/<ep>.json by hand.
  `vlp script` writes a scaffold plus a brief (topic, research, keys) and validates the result.
* openai / gemini: optional, key-based, behind the same interface. Their output is always marked
  needs_review; the model is never trusted alone.
"""
