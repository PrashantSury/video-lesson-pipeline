"""Sprint 14 (B2): IQ / mental-ability strategy, including textbookless IQ (Q133).

Observe pattern -> compare -> infer/eliminate -> reveal. Initial Wave 1 generators:
number series, letter series and classification (P5a/b/c). Each uses a bounded rule family
and a deterministic solver; a prompt is rejected (review) when no rule in the family fits,
when competing rules predict different answers, or when options are not unique.
Generated questions are ``original_generated`` (never PYQ) and still need human review.
Visual intent is original semantic data (number arrays, letter grids, classification cards);
no textbook crop is required.
"""

from __future__ import annotations

import itertools
import random
import re
from dataclasses import dataclass, field
from typing import Any

from vlp.lessons.pedagogy_plan import Finding, VisualIntent
from vlp.subject_strategies.base import (
    BaseStrategy,
    BeatSpec,
    SourceUnit,
    StrategyInput,
    StrategyProfileRules,
    literal,
    non_teaching_plan,
    phrases,
    question_cues,
)

IQ_TYPES: tuple[str, ...] = ("number_series", "letter_series", "classification", "instruction_following")
LATIN_ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
# Marathi/Hindi varnamala (svar + vyanjan) in traditional order.
DEVANAGARI_ALPHABET = (
    "अ", "आ", "इ", "ई", "उ", "ऊ", "ए", "ऐ", "ओ", "औ",
    "क", "ख", "ग", "घ", "च", "छ", "ज", "झ", "ट", "ठ", "ड", "ढ",
    "त", "थ", "द", "ध", "न", "प", "फ", "ब", "भ", "म", "य", "र",
    "ल", "व", "श", "ष", "स", "ह",
)


@dataclass
class IQSolution:
    iq_type: str
    prompt: list[str]
    answer: str = ""
    rule: str = ""
    rule_family: str = ""
    steps: list[str] = field(default_factory=list)
    candidates: dict[str, str] = field(default_factory=dict)
    options: list[str] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)
    origin: str = "original_generated"

    @property
    def solved(self) -> bool:
        return bool(self.answer) and not any(f.severity in {"blocking", "review"} for f in self.findings)

    def semantic(self) -> dict[str, Any]:
        return {
            "iq_type": self.iq_type,
            "prompt": list(self.prompt),
            "answer": self.answer,
            "rule": self.rule,
            "rule_family": self.rule_family,
            "steps": list(self.steps),
            "options": list(self.options),
            "origin": self.origin,
        }


def detect_iq_type(inp: StrategyInput) -> str:
    if inp.iq_type in IQ_TYPES:
        return inp.iq_type
    text = " ".join([inp.topic_title] + [u.title + " " + u.text + " " + u.kind for u in inp.source_units]).lower()
    if any(k in text for k in ("सूचनापालन", "जोडाक्षर", "instruction", "conjunct", "follow instruction")):
        return "instruction_following"
    if any(k in text for k in ("classification", "odd one", "odd-one", "वर्गीकरण", "गट", "आकृत")):
        return "classification"
    if any(k in text for k in ("letter", "alphabet", "अक्षर")):
        return "letter_series"
    if any(k in text for k in ("number", "series", "संख्या", "मालिका")) or re.search(r"\d+\s*,\s*\d+", text):
        return "number_series"
    return ""


def _prompt_text(units: list[SourceUnit]) -> str:
    for u in units:
        if u.kind in {"question", "series", "prompt", "item"} and u.text.strip():
            return u.text
    return " ".join(u.text for u in units)


# --- number series -----------------------------------------------------------------------


def _number_candidates(seq: list[int]) -> dict[str, tuple[str, int, list[str]]]:
    """Rules in the bounded family that fit all given terms: name -> (family, next, steps)."""
    out: dict[str, tuple[str, int, list[str]]] = {}
    if len(seq) < 3:
        return out
    diffs = [b - a for a, b in itertools.pairwise(seq)]
    if len(set(diffs)) == 1:
        d = diffs[0]
        out[f"arithmetic(+{d})"] = ("arithmetic", seq[-1] + d, [f"difference {d}"] * len(diffs))
    dd = [b - a for a, b in itertools.pairwise(diffs)]
    if len(diffs) >= 2 and len(set(dd)) == 1 and dd[0] != 0:
        nd = diffs[-1] + dd[0]
        out[f"increasing_difference(+{dd[0]})"] = (
            "arithmetic",
            seq[-1] + nd,
            [f"differences {diffs}"],
        )
    if all(a != 0 for a in seq[:-1]):
        ratios = [b / a for a, b in itertools.pairwise(seq)]
        if len(set(ratios)) == 1 and ratios[0] == int(ratios[0]) and ratios[0] not in (0, 1):
            r = int(ratios[0])
            out[f"geometric(x{r})"] = ("geometric", seq[-1] * r, [f"ratio {r}"] * len(ratios))
    roots = [round(n ** (1 / 2)) for n in seq]
    if all(r * r == n for r, n in zip(roots, seq, strict=True)):
        rd = [b - a for a, b in itertools.pairwise(roots)]
        if len(set(rd)) == 1 and rd[0] != 0:
            nxt = roots[-1] + rd[0]
            out["consecutive_squares"] = ("squares", nxt * nxt, [f"{r}^2 = {n}" for r, n in zip(roots, seq, strict=True)])
    cubes = [round(abs(n) ** (1 / 3)) * (1 if n >= 0 else -1) for n in seq]
    if all(c**3 == n for c, n in zip(cubes, seq, strict=True)):
        cd = [b - a for a, b in itertools.pairwise(cubes)]
        if len(set(cd)) == 1 and cd[0] != 0:
            nxt = cubes[-1] + cd[0]
            out["consecutive_cubes"] = ("cubes", nxt**3, [f"{c}^3 = {n}" for c, n in zip(cubes, seq, strict=True)])
    if len(seq) >= 4 and all(seq[i] == seq[i - 1] + seq[i - 2] for i in range(2, len(seq))):
        out["fibonacci_like"] = ("additive", seq[-1] + seq[-2], ["each term = sum of previous two"])
    if len(seq) >= 3 and all(seq[i] == 2 * seq[i - 1] + 1 for i in range(1, len(seq))):
        out["double_plus_one"] = ("linear", 2 * seq[-1] + 1, ["each term = 2 x previous + 1"])
    return out


def solve_number_series(text: str, options: list[str] | None = None) -> IQSolution:
    tokens = re.findall(r"-?\d+|\?|_{2,}", text)
    sol = IQSolution("number_series", tokens, options=list(options or []))
    if tokens.count("?") + sum(1 for t in tokens if t.startswith("__")) > 1:
        sol.findings.append(Finding("iq_multiple_blanks", "review", "more than one missing term"))
        return sol
    missing_at_end = bool(tokens) and (tokens[-1] == "?" or tokens[-1].startswith("__"))
    nums_tokens = [t for t in tokens if t not in {"?"} and not t.startswith("__")]
    try:
        seq = [int(t) for t in nums_tokens]
    except ValueError:
        seq = []
    if len(seq) < 3:
        sol.findings.append(Finding("iq_too_few_terms", "review", "number series needs at least three given terms"))
        return sol
    if not missing_at_end:
        sol.findings.append(Finding("iq_unsupported_blank", "review", "only a missing final term is supported"))
        return sol
    cands = _number_candidates(seq)
    sol.candidates = {k: str(v[1]) for k, v in cands.items()}
    answers = set(sol.candidates.values())
    if not cands:
        sol.findings.append(Finding("iq_no_rule", "review", "no rule in the bounded family fits the series"))
        return sol
    if len(answers) > 1:
        sol.findings.append(
            Finding("iq_ambiguous_pattern", "review", f"competing rules predict different answers: {sol.candidates}")
        )
        return sol
    name = sorted(cands)[0]
    family, nxt, steps = cands[name]
    sol.rule, sol.rule_family, sol.answer, sol.steps = name, family, str(nxt), steps
    _check_options(sol)
    return sol


def _check_options(sol: IQSolution) -> None:
    if not sol.options:
        return
    if len(sol.options) != len(set(sol.options)):
        sol.findings.append(Finding("iq_duplicate_options", "review", "options contain duplicates"))
    correct = [o for o in sol.options if o.strip() == sol.answer]
    if len(correct) != 1:
        sol.findings.append(Finding("iq_options_answer_mismatch", "review", "options must contain exactly one correct answer"))
    competing = {v for v in sol.candidates.values() if v != sol.answer}
    if any(o.strip() in competing for o in sol.options):
        sol.findings.append(Finding("iq_competing_option", "review", "an option matches a competing rule"))


# --- letter series -----------------------------------------------------------------------


def _alphabet(tokens: list[str]) -> tuple[str, tuple[str, ...]] | None:
    if all(len(t) == 1 and t.upper() in LATIN_ALPHABET for t in tokens):
        return "latin", tuple(LATIN_ALPHABET)
    if all(t in DEVANAGARI_ALPHABET for t in tokens):
        return "devanagari", DEVANAGARI_ALPHABET
    return None


def solve_letter_series(text: str, options: list[str] | None = None) -> IQSolution:
    body = text.split(":", 1)[1] if ":" in text else text
    raw = [t.strip() for t in re.split(r"[,\s]+", body) if t.strip()]
    tokens = [t for t in raw if t not in {"."}]
    sol = IQSolution("letter_series", tokens, options=list(options or []))
    blanks = [i for i, t in enumerate(tokens) if t == "?" or t.startswith("__")]
    if len(blanks) != 1 or blanks[0] != len(tokens) - 1:
        sol.findings.append(Finding("iq_unsupported_blank", "review", "letter series needs exactly one missing final term"))
        return sol
    given = tokens[:-1]
    alpha = _alphabet(given)
    if alpha is None or len(given) < 3:
        sol.findings.append(Finding("iq_unknown_alphabet", "review", "letters must share one known alphabet and have >= 3 terms"))
        return sol
    name, letters = alpha
    idx = [letters.index(t.upper() if name == "latin" else t) for t in given]
    n = len(letters)
    steps = [(b - a) % n for a, b in itertools.pairwise(idx)]
    cands: dict[str, int] = {}
    if len(set(steps)) == 1 and steps[0] != 0:
        cands[f"constant_step(+{steps[0]})"] = (idx[-1] + steps[0]) % n
    sd = [(b - a) for a, b in itertools.pairwise(steps)]
    if len(sd) >= 1 and len(set(sd)) == 1 and sd[0] != 0:
        cands[f"growing_step(+{sd[0]})"] = (idx[-1] + steps[-1] + sd[0]) % n
    sol.candidates = {k: letters[v] for k, v in cands.items()}
    if not cands:
        sol.findings.append(Finding("iq_no_rule", "review", "no letter rule in the bounded family fits"))
        return sol
    if len(set(sol.candidates.values())) > 1:
        sol.findings.append(Finding("iq_ambiguous_pattern", "review", f"competing letter rules: {sol.candidates}"))
        return sol
    rule = sorted(cands)[0]
    sol.rule, sol.rule_family, sol.answer = rule, f"letter_{name}", letters[cands[rule]]
    sol.steps = [f"alphabet={name}", f"positions={idx}", f"steps={steps}"]
    _check_options(sol)
    return sol


# --- classification ----------------------------------------------------------------------

_PRIMES = {2, 3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37, 41, 43, 47, 53, 59, 61, 67, 71, 73, 79, 83, 89, 97}

GEOMETRY_SHAPES: dict[str, dict[str, Any]] = {
    "triangle": {
        "shape": "triangle", "sides": 3, "corners": 3, "boundary": "straight",
        "equal_sides": False, "label_mr": "त्रिकोण", "label_en": "Triangle",
    },
    "square": {
        "shape": "square", "sides": 4, "corners": 4, "boundary": "straight",
        "equal_sides": True, "label_mr": "चौरस", "label_en": "Square",
    },
    "rectangle": {
        "shape": "rectangle", "sides": 4, "corners": 4, "boundary": "straight",
        "equal_sides": False, "label_mr": "आयत", "label_en": "Rectangle",
    },
    "quadrilateral": {
        "shape": "quadrilateral", "sides": 4, "corners": 4, "boundary": "straight",
        "equal_sides": False, "label_mr": "चौकोन", "label_en": "Quadrilateral",
    },
    "pentagon": {
        "shape": "pentagon", "sides": 5, "corners": 5, "boundary": "straight",
        "equal_sides": True, "label_mr": "पंचकोन", "label_en": "Pentagon",
    },
    "hexagon": {
        "shape": "hexagon", "sides": 6, "corners": 6, "boundary": "straight",
        "equal_sides": True, "label_mr": "षट्कोन", "label_en": "Hexagon",
    },
    "circle": {
        "shape": "circle", "sides": 0, "corners": 0, "boundary": "curved",
        "equal_sides": False, "label_mr": "वर्तुळ", "label_en": "Circle",
    },
    "oval": {
        "shape": "oval", "sides": 0, "corners": 0, "boundary": "curved",
        "equal_sides": False, "label_mr": "लंबवर्तुळ", "label_en": "Oval",
    },
}

_SHAPE_ALIASES: dict[str, str] = {
    "triangle": "triangle", "त्रिकोण": "triangle",
    "square": "square", "चौरस": "square",
    "rectangle": "rectangle", "आयत": "rectangle",
    "quadrilateral": "quadrilateral", "चौकोन": "quadrilateral",
    "pentagon": "pentagon", "पंचकोन": "pentagon",
    "hexagon": "hexagon", "षट्कोन": "hexagon", "षटकोन": "hexagon",
    "circle": "circle", "वर्तुळ": "circle", "वर्तुळा": "circle", "गोल": "circle",
    "oval": "oval", "लंबवर्तुळ": "oval",
}


def resolve_geometry_shape(token: str) -> dict[str, Any] | None:
    """Resolve a Marathi or English shape name to its canonical geometric properties."""
    clean = str(token or "").strip().lower()
    key = _SHAPE_ALIASES.get(clean)
    if key is None:
        for alias, target in _SHAPE_ALIASES.items():
            if alias in clean:
                key = target
                break
    return dict(GEOMETRY_SHAPES[key]) if key is not None else None


def extract_geometry_shapes(text: str) -> list[dict[str, Any]]:
    """Extract unique geometric shapes referenced in ``text`` in appearance order."""
    low = str(text or "").lower()
    hits: list[tuple[int, str]] = []
    for alias, target in _SHAPE_ALIASES.items():
        pos = low.find(alias)
        if pos >= 0:
            hits.append((pos, target))
    hits.sort(key=lambda pair: pair[0])
    seen: set[str] = set()
    out: list[dict[str, Any]] = []
    for _, key in hits:
        if key not in seen:
            seen.add(key)
            out.append(dict(GEOMETRY_SHAPES[key]))
    return out


def solve_classification(text: str, verified_facts: dict[str, str] | None = None) -> IQSolution:
    """Odd-one-out over numbers, geometric figures, or verified semantic categories."""
    body = text.split(":", 1)[1] if ":" in text else text
    items = [t.strip() for t in re.split(r"[,;]", body) if t.strip()]
    sol = IQSolution("classification", items)
    if len(items) < 4:
        sol.findings.append(Finding("iq_too_few_items", "review", "classification needs at least four items"))
        return sol
    rules: dict[str, list[str]] = {}
    geo_props = [resolve_geometry_shape(t) for t in items]
    if all(re.fullmatch(r"\d+", t) for t in items):
        nums = [int(t) for t in items]
        checks = {
            "even": [n % 2 == 0 for n in nums],
            "prime": [n in _PRIMES for n in nums],
            "perfect_square": [round(n**0.5) ** 2 == n for n in nums],
            "multiple_of_3": [n % 3 == 0 for n in nums],
        }
        for rule, flags in checks.items():
            if sum(flags) == len(flags) - 1:
                rules[rule] = [items[i] for i, f in enumerate(flags) if not f]
    elif all(p is not None for p in geo_props):
        props = [p for p in geo_props if p is not None]
        primary_attrs: tuple[str, ...] = ("boundary", "sides", "corners")
        for attr in primary_attrs:
            vals = [p[attr] for p in props]
            unique_vals = set(vals)
            if len(unique_vals) == 2:
                for val in unique_vals:
                    if vals.count(val) == 1:
                        odd_idx = vals.index(val)
                        rules[f"geometry_{attr}!={val}"] = [items[odd_idx]]
        # Only compare equal_sides when all shapes share the same straight-sided polygon count.
        if not rules and all(p["boundary"] == "straight" for p in props) and len({p["sides"] for p in props}) == 1:
            eq_vals = [p["equal_sides"] for p in props]
            unique_eq = set(eq_vals)
            if len(unique_eq) == 2:
                for val in unique_eq:
                    if eq_vals.count(val) == 1:
                        rules[f"geometry_equal_sides!={val}"] = [items[eq_vals.index(val)]]
        if rules:
            sol.steps = [
                f"{items[i]}: {p['sides']} sides, {p['corners']} corners, {p['boundary']}"
                for i, p in enumerate(props)
            ]
    elif verified_facts:
        missing = [t for t in items if t not in verified_facts]
        if missing:
            sol.findings.append(Finding("iq_unverified_category", "review", f"no verified category fact for {missing}"))
            return sol
        cats = [verified_facts[t] for t in items]
        for c in set(cats):
            if cats.count(c) == 1 and len(set(cats)) == 2:
                rules[f"category!={c}"] = [items[cats.index(c)]]
    else:
        sol.findings.append(
            Finding("iq_unverified_category", "review", "semantic classification needs verified category facts")
        )
        return sol
    sol.candidates = {k: v[0] for k, v in rules.items()}
    odds = {v[0] for v in rules.values()}
    if not rules:
        sol.findings.append(Finding("iq_no_rule", "review", "no declared rule yields exactly one odd item"))
        return sol
    if len(odds) > 1:
        sol.findings.append(Finding("iq_ambiguous_pattern", "review", f"rules disagree on the odd item: {sol.candidates}"))
        return sol
    sol.rule = sorted(rules)[0]
    sol.rule_family = "classification"
    sol.answer = odds.pop()
    if not sol.steps:
        sol.steps = [f"rule {sol.rule}: all other items share it; {sol.answer} does not"]
    return sol


def _options(units: list[SourceUnit]) -> list[str]:
    for u in units:
        if u.kind == "options":
            return [t.strip() for t in re.split(r"[,;|]", u.text) if t.strip()]
    return []


def _facts(units: list[SourceUnit]) -> dict[str, str]:
    facts: dict[str, str] = {}
    for u in units:
        if u.kind in {"category_facts", "facts"}:
            for part in re.split(r"[;\n]", u.text):
                if "=" in part:
                    k, v = part.split("=", 1)
                    facts[k.strip()] = v.strip().lower()
    return facts


_CONJUNCT_RE = re.compile(r"[\u0915-\u0939]\u094d[\u0915-\u0939]")


def solve_instruction_following(text: str, options: list[str] | None = None) -> IQSolution:
    """Deterministically inspect Devanagari conjuncts (जोडाक्षरे) or positional instruction clues."""
    tokens = [t.strip(".,;:!?।‘’'\"()") for t in re.split(r"[\s,;]+", text or "") if t.strip()]
    sol = IQSolution("instruction_following", tokens, options=list(options or []))
    conjunct_hits: list[tuple[str, list[str]]] = []
    for tok in (options or tokens):
        found = _CONJUNCT_RE.findall(tok)
        if found:
            conjunct_hits.append((tok, found))
    if conjunct_hits:
        sol.rule = "devanagari_conjunct_present"
        sol.rule_family = "instruction_following"
        sol.steps = [f"{word}: conjunct {', '.join(clusters)}" for word, clusters in conjunct_hits[:6]]
        if options and len(conjunct_hits) == 1:
            sol.answer = conjunct_hits[0][0]
            sol.candidates = {sol.rule: sol.answer}
        elif not options:
            sol.answer = conjunct_hits[0][1][0]
            sol.candidates = {sol.rule: sol.answer}
        else:
            sol.findings.append(
                Finding("iq_ambiguous_conjunct", "review", f"multiple options contain conjuncts: {conjunct_hits}")
            )
    else:
        sol.findings.append(
            Finding("iq_no_conjunct_found", "review", "no Devanagari conjunct rule matched this prompt")
        )
    return sol


def solve(inp: StrategyInput, iq_type: str) -> IQSolution:
    units = inp.source_units
    text = _prompt_text([u for u in units if u.kind not in {"options", "category_facts", "facts"}])
    if iq_type == "number_series":
        return solve_number_series(text, _options(units))
    if iq_type == "letter_series":
        return solve_letter_series(text, _options(units))
    if iq_type == "instruction_following":
        return solve_instruction_following(text, _options(units))
    return solve_classification(text, _facts(units) or None)


def variant(sol: IQSolution, seed: int) -> IQSolution:
    """Deterministic seeded practice variant from the same bounded rule family."""
    rng = random.Random(seed)
    if sol.iq_type == "number_series" and sol.rule_family in {"squares", "arithmetic", "geometric"}:
        if sol.rule_family == "squares":
            start = rng.randint(1, 5)
            seq = [(start + i) ** 2 for i in range(4)]
        elif sol.rule_family == "arithmetic":
            d = int(sol.rule.split("+")[1].rstrip(")")) if sol.rule.startswith("arithmetic") else 2
            start = rng.randint(1, 9)
            seq = [start + i * d for i in range(4)]
        else:
            r = int(sol.rule.split("x")[1].rstrip(")"))
            start = rng.randint(1, 4)
            seq = [start * r**i for i in range(4)]
        return solve_number_series(", ".join(str(n) for n in seq) + ", ?")
    if sol.iq_type == "letter_series" and sol.rule_family == "letter_latin" and sol.rule.startswith("constant_step"):
        step = int(sol.rule.split("+")[1].rstrip(")"))
        start = rng.randint(0, 5)
        letters = [LATIN_ALPHABET[(start + i * step) % 26] for i in range(4)]
        return solve_letter_series(", ".join(letters) + ", ?")
    return sol


_VISUAL = {
    "number_series": "number_array",
    "letter_series": "letter_grid",
    "classification": "classification_cards",
    "instruction_following": "annotated_text",
}


class IQStrategy(BaseStrategy):
    strategy_id = "iq"
    version = "b2.1"
    is_iq = True

    def plan(self, data):  # type: ignore[no-untyped-def]
        from vlp.subject_strategies.base import coerce_input, mode_gate

        inp = coerce_input(data)
        gated = mode_gate(inp, self.strategy_id, self.version, iq=True)
        if gated is not None:
            return gated
        iq_type = detect_iq_type(inp)
        if iq_type not in IQ_TYPES:
            return non_teaching_plan(
                inp,
                strategy_id=self.strategy_id,
                strategy_version=self.version,
                status="blocked",
                findings=[
                    Finding(
                        "iq_type_unsupported",
                        "blocking",
                        "IQ objective type is unsupported or unknown; supported: " + ", ".join(IQ_TYPES),
                    )
                ],
                unit_reason="unsupported IQ type",
            )
        return super().plan(inp)

    def build_specs(self, inp: StrategyInput) -> tuple[list[BeatSpec], dict[str, str], list[Finding]]:
        p = phrases(inp.medium)
        iq_type = detect_iq_type(inp)
        units = [u for u in inp.source_units if u.text.strip()]
        ids = [u.unit_id for u in units]
        sol = solve(inp, iq_type)
        findings = list(sol.findings)
        if sol.answer:
            findings.append(
                Finding("original_generated_review", "review", "original generated IQ item: needs human review; not a PYQ")
            )
        seed = inp.derived_seed()
        depth = inp.depth_profile
        prompt = ", ".join(sol.prompt)
        visual_kind = _VISUAL.get(iq_type, "pattern_grid")
        answer = sol.answer or "(needs review)"
        rule = sol.rule or "(no unique supported rule)"
        specs: list[BeatSpec] = [
            BeatSpec(
                "hook",
                "observe_pattern_hook",
                f"{p['hook']}: {inp.topic_title or iq_type}. {prompt}",
                source_unit_ids=ids[:1],
                visual=VisualIntent(visual_kind, "show the pattern to observe", ids[:1], semantic=sol.semantic()),
                pacing="observation",
                evidence_origin="rule",
            ),
            BeatSpec(
                "concept",
                "rule_concept",
                f"{p['concept']}: " + (" ".join(u.text for u in units if u.kind in {"rule", "concept", "bank"}) or rule),
                literal_text=literal([u for u in units if u.kind in {"rule", "concept", "bank"}]),
                source_unit_ids=ids,
                visual=VisualIntent("annotated_text", "state the rule family", ids, semantic={"rule_family": sol.rule_family}),
                evidence_origin="bank",
            ),
        ]
        for n in range(StrategyProfileRules.extra_concept(depth)):
            specs.append(
                BeatSpec(
                    "concept",
                    "compare_candidates" if n == 0 else "rule_limits",
                    ("Compare candidate rules: " + str(sol.candidates))
                    if n == 0
                    else "A finite pattern can have many continuations; keep the declared rule family.",
                    source_unit_ids=ids,
                    visual=VisualIntent(visual_kind, "compare candidate rules", ids, semantic={"candidates": sol.candidates}),
                    evidence_origin="rule",
                )
            )
        specs.append(
            BeatSpec(
                "guided_application",
                "guided_rule_discovery",
                f"{p['guided']}: " + "; ".join(sol.steps or [rule]) + f". Rule: {rule}",
                source_unit_ids=ids,
                visual=VisualIntent(visual_kind, "discover the rule step by step", ids, semantic=sol.semantic()),
                cues=question_cues(prompt, answer, f"rule {rule}", inp.medium),
                pacing="question",
                evidence_origin="rule",
            )
        )
        for n in range(StrategyProfileRules.extra_guided(depth)):
            specs.append(
                BeatSpec(
                    "guided_application",
                    "worked_check" if n == 0 else "eliminate_alternatives",
                    (f"Check: applying {rule} reproduces every given term and gives {answer}." if n == 0
                     else f"Eliminate alternatives: candidates {sol.candidates or {rule: answer}}."),
                    source_unit_ids=ids,
                    visual=VisualIntent(visual_kind, "verify the rule against all terms", ids, semantic=sol.semantic()),
                    evidence_origin="rule",
                )
            )
        specs.append(
            BeatSpec(
                "misconception",
                "pattern_misconception",
                f"{p['misconception']}: guessing the next term without checking every given term, or mixing rule families.",
                source_unit_ids=ids,
                visual=VisualIntent(visual_kind, "show why a wrong guess fails on a given term", ids),
                evidence_origin="rule",
            )
        )
        for n in range(1 + StrategyProfileRules.extra_practice(depth)):
            var = variant(sol, seed + n) if sol.answer else sol
            vprompt = ", ".join(var.prompt)
            specs.append(
                BeatSpec(
                    "practice",
                    "practice_variant",
                    f"{p['practice']}: {vprompt}",
                    source_unit_ids=ids[:1],
                    visual=VisualIntent(
                        visual_kind, "original practice item with thinking pause", ids[:1], semantic=var.semantic()
                    ),
                    cues=question_cues(vprompt, var.answer or "(needs review)", f"rule {var.rule or rule}", inp.medium),
                    pacing="question",
                    evidence_origin="generated",
                )
            )
        specs.append(
            BeatSpec(
                "recap",
                "recap_rule",
                f"{p['recap']}: {iq_type} - rule {rule}; check every term before answering.",
                source_unit_ids=ids,
                visual=VisualIntent("recap_points", "recap the rule and checking method", ids, semantic={"rule": rule}),
                evidence_origin="rule",
            )
        )
        return specs, {}, findings
