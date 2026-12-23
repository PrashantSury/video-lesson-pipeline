"""Base contracts, Learning Studio palette, SVG builder, and XML/safety validators for VLP C2 diagrams.

Pure-Python deterministic SVG generation:
- Zero paid cloud APIs, zero third-party runtime dependencies.
- Zero external URLs anywhere in generated SVG markup.
- Truthful visible labels matching semantic inputs across Marathi, English, and Hindi.
"""

from __future__ import annotations

import hashlib
import json
import re
import xml.etree.ElementTree as ET
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any
from xml.sax.saxutils import escape as _xml_escape

SVG_NS = "http://www.w3.org/2000/svg"
MEDIA: tuple[str, ...] = ("marathi", "english", "hindi")
MEDIUM_ALIASES: dict[str, str] = {
    "mr": "marathi",
    "marathi": "marathi",
    "en": "english",
    "english": "english",
    "hi": "hindi",
    "hindi": "hindi",
}

DEFAULT_WIDTH = 960
DEFAULT_HEIGHT = 540
MIN_WIDTH = 240
MIN_HEIGHT = 160
MAX_WIDTH = 3840
MAX_HEIGHT = 2160

FONT_STACK = "'Noto Sans Devanagari', 'Noto Sans', 'DejaVu Sans', sans-serif"

_FORBIDDEN_URL_RE = re.compile(
    r"(?:https?://|ftp://|file://|data:|javascript:|vbscript:|(?:href|src|url)\s*[=(]\s*['\"]?\s*//)",
    re.IGNORECASE,
)
_FORBIDDEN_TAGS = frozenset({"image", "script", "foreignobject", "iframe", "object", "embed", "audio", "video"})

ARTIFACT_CONTRACT_KEYS: tuple[str, ...] = (
    "diagram_id",
    "kind",
    "subject",
    "medium",
    "title",
    "svg_markup",
    "width",
    "height",
    "labels",
    "provenance_digest",
    "warnings",
)


class DiagramError(ValueError):
    """Base error for visual diagram generation and validation."""


class DiagramValidationError(DiagramError):
    """Raised when diagram specs, parameters, or SVG markup fail validation."""


class UnknownDiagramKindError(DiagramError):
    """Raised when a requested diagram kind is not registered."""


@dataclass(frozen=True)
class Palette:
    """Learning Studio WCAG-AA color tokens for deterministic SVG diagrams."""

    name: str
    bg: str
    surface: str
    surface_alt: str
    ink: str
    muted: str
    border: str
    primary: str
    primary_soft: str
    accent: str
    accent_soft: str
    secondary: str
    secondary_soft: str
    danger: str
    danger_soft: str
    success: str
    success_soft: str
    series: tuple[str, ...]


PALETTES: dict[str, Palette] = {
    "light": Palette(
        name="light",
        bg="#FAF8F5",
        surface="#FFFFFF",
        surface_alt="#F1EDE6",
        ink="#1F2430",
        muted="#525C6E",
        border="#D4CCC0",
        primary="#1D4ED8",
        primary_soft="#DBEAFE",
        accent="#C2410C",
        accent_soft="#FFEDD5",
        secondary="#0F766E",
        secondary_soft="#CCFBF1",
        danger="#B91C1C",
        danger_soft="#FEE2E2",
        success="#15803D",
        success_soft="#DCFCE7",
        series=("#1D4ED8", "#0F766E", "#C2410C", "#6D28D9", "#BE123C", "#0369A1"),
    ),
    "dark": Palette(
        name="dark",
        bg="#141821",
        surface="#1E2433",
        surface_alt="#262E40",
        ink="#F8FAFC",
        muted="#94A3B8",
        border="#3B4559",
        primary="#60A5FA",
        primary_soft="#1E3A5F",
        accent="#FBBF24",
        accent_soft="#451A03",
        secondary="#2DD4BF",
        secondary_soft="#134E4A",
        danger="#F87171",
        danger_soft="#450A0A",
        success="#4ADE80",
        success_soft="#052E16",
        series=("#60A5FA", "#2DD4BF", "#FBBF24", "#A78BFA", "#FB7185", "#38BDF8"),
    ),
}


def get_palette(theme: str = "light") -> Palette:
    """Return a Learning Studio color palette by theme name."""
    key = theme.strip().lower() if isinstance(theme, str) else ""
    if key not in PALETTES:
        raise DiagramValidationError(f"Unsupported theme {theme!r}; expected one of {sorted(PALETTES)}")
    return PALETTES[key]


def normalize_medium(medium: str) -> str:
    """Normalize medium codes/names (mr/en/hi or marathi/english/hindi) to canonical form."""
    if not isinstance(medium, str):
        raise DiagramValidationError(f"Medium must be a string, got {type(medium).__name__}")
    key = medium.strip().lower()
    if key not in MEDIUM_ALIASES:
        raise DiagramValidationError(
            f"Unsupported medium {medium!r}; expected one of 'mr', 'en', 'hi', 'marathi', 'english', 'hindi'"
        )
    return MEDIUM_ALIASES[key]


def escape_xml(value: object) -> str:
    """Escape text for safe inclusion in XML element text and attributes."""
    text = "" if value is None else str(value)
    return _xml_escape(text, {'"': "&quot;", "'": "&apos;"})


def fmt(value: float) -> str:
    """Format numeric SVG coordinates deterministically without trailing zeros."""
    if abs(value) < 1e-9:
        return "0"
    rendered = f"{value:.2f}"
    if "." in rendered:
        rendered = rendered.rstrip("0").rstrip(".")
    return rendered


def check_no_external_url_in_text(text: str, *, field_name: str = "input") -> None:
    """Reject strings that attempt to embed external URLs or script URIs."""
    match = _FORBIDDEN_URL_RE.search(text)
    if match:
        raise DiagramValidationError(f"Forbidden external URL or URI scheme in {field_name}: {match.group(0)!r}")


def _validate_dimensions(width: Any, height: Any) -> tuple[int, int]:
    if isinstance(width, bool) or not isinstance(width, int):
        raise DiagramValidationError(f"width must be an integer, got {width!r}")
    if isinstance(height, bool) or not isinstance(height, int):
        raise DiagramValidationError(f"height must be an integer, got {height!r}")
    if not (MIN_WIDTH <= width <= MAX_WIDTH):
        raise DiagramValidationError(f"width must be between {MIN_WIDTH} and {MAX_WIDTH}, got {width}")
    if not (MIN_HEIGHT <= height <= MAX_HEIGHT):
        raise DiagramValidationError(f"height must be between {MIN_HEIGHT} and {MAX_HEIGHT}, got {height}")
    return width, height


def _check_nested_strings_for_urls(value: Any, path: str = "params") -> None:
    if isinstance(value, str):
        check_no_external_url_in_text(value, field_name=path)
    elif isinstance(value, Mapping):
        for k, v in value.items():
            _check_nested_strings_for_urls(v, f"{path}.{k}")
    elif isinstance(value, (list, tuple)):
        for idx, item in enumerate(value):
            _check_nested_strings_for_urls(item, f"{path}[{idx}]")


@dataclass(frozen=True)
class DiagramSpec:
    """Normalized semantic input specification for a deterministic C2 SVG diagram."""

    kind: str
    subject: str
    medium: str
    title: str
    params: dict[str, Any] = field(default_factory=dict)
    diagram_id: str = ""
    width: int = DEFAULT_WIDTH
    height: int = DEFAULT_HEIGHT
    theme: str = "light"

    def __post_init__(self) -> None:
        if not isinstance(self.kind, str) or not self.kind.strip():
            raise DiagramValidationError("kind must be a non-empty string")
        if not isinstance(self.subject, str) or not self.subject.strip():
            raise DiagramValidationError("subject must be a non-empty string")
        if not isinstance(self.title, str) or not self.title.strip():
            raise DiagramValidationError("title must be a non-empty string")
        if not isinstance(self.params, Mapping):
            raise DiagramValidationError("params must be a mapping")
        norm_medium = normalize_medium(self.medium)
        width, height = _validate_dimensions(self.width, self.height)
        palette = get_palette(self.theme)
        check_no_external_url_in_text(self.title, field_name="title")
        check_no_external_url_in_text(self.subject, field_name="subject")
        _check_nested_strings_for_urls(self.params, "params")

        object.__setattr__(self, "kind", self.kind.strip().lower())
        object.__setattr__(self, "subject", self.subject.strip())
        object.__setattr__(self, "medium", norm_medium)
        object.__setattr__(self, "title", self.title.strip())
        object.__setattr__(self, "params", dict(self.params))
        object.__setattr__(self, "diagram_id", self.diagram_id.strip() if isinstance(self.diagram_id, str) else "")
        object.__setattr__(self, "width", width)
        object.__setattr__(self, "height", height)
        object.__setattr__(self, "theme", palette.name)

    def to_dict(self) -> dict[str, Any]:
        """Serialize the normalized spec into a canonical dictionary."""
        return {
            "diagram_id": self.diagram_id,
            "kind": self.kind,
            "subject": self.subject,
            "medium": self.medium,
            "title": self.title,
            "params": self.params,
            "width": self.width,
            "height": self.height,
            "theme": self.theme,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> DiagramSpec:
        """Build a validated DiagramSpec from a mapping (accepts 'params' or 'payload')."""
        if not isinstance(data, Mapping):
            raise DiagramValidationError("Diagram spec must be a mapping")
        params_raw = data.get("params")
        if params_raw is None:
            params_raw = data.get("payload", {})
        if not isinstance(params_raw, Mapping):
            raise DiagramValidationError("params/payload must be a mapping")
        return cls(
            kind=data.get("kind", ""),
            subject=data.get("subject", ""),
            medium=data.get("medium", ""),
            title=data.get("title", ""),
            params=dict(params_raw),
            diagram_id=str(data.get("diagram_id", "")),
            width=data.get("width", DEFAULT_WIDTH),
            height=data.get("height", DEFAULT_HEIGHT),
            theme=str(data.get("theme", "light")),
        )


@dataclass(frozen=True)
class DiagramArtifact:
    """Agreed C2 output contract for a generated and validated SVG diagram."""

    diagram_id: str
    kind: str
    subject: str
    medium: str
    title: str
    svg_markup: str
    width: int
    height: int
    labels: list[str]
    provenance_digest: str
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        """Serialize artifact matching the exact agreed C2 contract keys."""
        return {
            "diagram_id": self.diagram_id,
            "kind": self.kind,
            "subject": self.subject,
            "medium": self.medium,
            "title": self.title,
            "svg_markup": self.svg_markup,
            "width": self.width,
            "height": self.height,
            "labels": list(self.labels),
            "provenance_digest": self.provenance_digest,
            "warnings": list(self.warnings),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> DiagramArtifact:
        """Deserialize and validate a DiagramArtifact from a dictionary."""
        if not isinstance(data, Mapping):
            raise DiagramValidationError("DiagramArtifact data must be a mapping")
        missing = [k for k in ARTIFACT_CONTRACT_KEYS if k not in data]
        if missing:
            raise DiagramValidationError(f"DiagramArtifact missing required keys: {missing}")
        width, height = _validate_dimensions(data["width"], data["height"])
        labels_raw = data["labels"]
        warnings_raw = data["warnings"]
        if not isinstance(labels_raw, list) or not all(isinstance(x, str) for x in labels_raw):
            raise DiagramValidationError("labels must be a list of strings")
        if not isinstance(warnings_raw, list) or not all(isinstance(x, str) for x in warnings_raw):
            raise DiagramValidationError("warnings must be a list of strings")
        return cls(
            diagram_id=str(data["diagram_id"]),
            kind=str(data["kind"]),
            subject=str(data["subject"]),
            medium=normalize_medium(str(data["medium"])),
            title=str(data["title"]),
            svg_markup=str(data["svg_markup"]),
            width=width,
            height=height,
            labels=list(labels_raw),
            provenance_digest=str(data["provenance_digest"]),
            warnings=list(warnings_raw),
        )


@dataclass(frozen=True)
class GeneratedDiagram:
    """Internal result returned by individual diagram generator functions."""

    svg_markup: str
    labels: list[str]
    warnings: list[str] = field(default_factory=list)


def deterministic_diagram_id(spec: DiagramSpec) -> str:
    """Compute a deterministic diagram ID when one is not explicitly supplied."""
    if spec.diagram_id:
        return spec.diagram_id
    payload = {
        "kind": spec.kind,
        "subject": spec.subject,
        "medium": spec.medium,
        "title": spec.title,
        "params": spec.params,
        "width": spec.width,
        "height": spec.height,
        "theme": spec.theme,
    }
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    short_hash = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12]
    return f"diag-{spec.kind}-{short_hash}"


def compute_provenance_digest(spec_dict: Mapping[str, Any], svg_markup: str) -> str:
    """Compute a canonical SHA-256 hex digest from normalized spec and SVG markup."""
    svg_hash = hashlib.sha256(svg_markup.encode("utf-8")).hexdigest()
    canonical = json.dumps(
        {"spec": spec_dict, "svg_sha256": svg_hash},
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _local_tag(tag: str) -> str:
    if "}" in tag:
        return tag.split("}", 1)[1].lower()
    return tag.lower()


def validate_svg_markup(svg_markup: str, *, expected_width: int | None = None, expected_height: int | None = None) -> ET.Element:
    """Validate well-formed SVG XML, viewBox, dimensions, and zero external URLs."""
    if not isinstance(svg_markup, str) or not svg_markup.strip():
        raise DiagramValidationError("svg_markup must be a non-empty string")

    # Strip only the standard root SVG namespace declaration before raw URL scanning.
    sanitized = svg_markup.replace(f'xmlns="{SVG_NS}"', "").replace(f"xmlns='{SVG_NS}'", "")
    url_match = _FORBIDDEN_URL_RE.search(sanitized)
    if url_match:
        raise DiagramValidationError(f"Generated SVG contains forbidden external URL or URI: {url_match.group(0)!r}")
    if "xlink:href" in sanitized.lower():
        raise DiagramValidationError("Generated SVG contains forbidden xlink:href attribute")

    try:
        root = ET.fromstring(svg_markup)
    except ET.ParseError as exc:
        raise DiagramValidationError(f"Invalid SVG XML: {exc}") from exc

    if _local_tag(root.tag) != "svg":
        raise DiagramValidationError(f"SVG root element must be <svg>, got <{root.tag}>")

    view_box = root.attrib.get("viewBox", "").strip()
    parts = view_box.split()
    if len(parts) != 4:
        raise DiagramValidationError(f"SVG must have a valid 4-part viewBox, got {view_box!r}")
    try:
        vb_vals = [float(p) for p in parts]
    except ValueError as exc:
        raise DiagramValidationError(f"Non-numeric viewBox values: {view_box!r}") from exc
    if vb_vals[2] <= 0 or vb_vals[3] <= 0:
        raise DiagramValidationError(f"SVG viewBox width and height must be positive, got {view_box!r}")

    if expected_width is not None and abs(vb_vals[2] - expected_width) > 1e-6:
        raise DiagramValidationError(f"viewBox width {vb_vals[2]} does not match expected width {expected_width}")
    if expected_height is not None and abs(vb_vals[3] - expected_height) > 1e-6:
        raise DiagramValidationError(f"viewBox height {vb_vals[3]} does not match expected height {expected_height}")

    for elem in root.iter():
        tag_name = _local_tag(elem.tag)
        if tag_name in _FORBIDDEN_TAGS:
            raise DiagramValidationError(f"Generated SVG contains forbidden element <{tag_name}>")
        for attr_name, attr_val in elem.attrib.items():
            attr_local = _local_tag(attr_name)
            if attr_local in {"href", "src"} and not attr_val.startswith("#"):
                raise DiagramValidationError(f"Forbidden external {attr_local} attribute: {attr_val!r}")
            if _FORBIDDEN_URL_RE.search(attr_val):
                raise DiagramValidationError(f"Forbidden URL in attribute {attr_name!r}: {attr_val!r}")
        if elem.text and _FORBIDDEN_URL_RE.search(elem.text):
            raise DiagramValidationError(f"Forbidden URL in SVG text node: {elem.text!r}")

    return root


def extract_visible_text(svg_markup: str) -> list[str]:
    """Extract all visible text strings from <text> and <tspan> elements in an SVG."""
    root = ET.fromstring(svg_markup)
    texts: list[str] = []
    for elem in root.iter():
        if _local_tag(elem.tag) in {"text", "tspan"}:
            combined = "".join(elem.itertext()).strip()
            if combined:
                texts.append(combined)
    return texts


class SvgCanvas:
    """Deterministic SVG document builder aligned with VLP Learning Studio design system."""

    def __init__(self, width: int, height: int, palette: Palette) -> None:
        self.width = width
        self.height = height
        self.palette = palette
        self._defs: list[str] = []
        self._def_ids: set[str] = set()
        self._elements: list[str] = []
        self._labels: list[str] = []
        self._label_seen: set[str] = set()
        self.rect(0, 0, width, height, fill=palette.bg, rx=16, ry=16)

    def record_label(self, text: str) -> None:
        cleaned = text.strip()
        if cleaned and cleaned not in self._label_seen:
            self._label_seen.add(cleaned)
            self._labels.append(cleaned)

    @property
    def labels(self) -> list[str]:
        return list(self._labels)

    def add_arrow_marker(self, marker_id: str, color: str) -> str:
        if marker_id not in self._def_ids:
            self._def_ids.add(marker_id)
            self._defs.append(
                f'<marker id="{escape_xml(marker_id)}" viewBox="0 0 10 10" refX="8" refY="5" '
                f'markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
                f'<path d="M 0 1.5 L 9 5 L 0 8.5 z" fill="{escape_xml(color)}"/>'
                f"</marker>"
            )
        return f"url(#{marker_id})"

    def add_raw(self, fragment: str) -> None:
        self._elements.append(fragment)

    def rect(
        self,
        x: float,
        y: float,
        w: float,
        h: float,
        *,
        fill: str = "none",
        stroke: str = "none",
        stroke_width: float = 0,
        rx: float = 0,
        ry: float = 0,
        opacity: float | None = None,
        dash: str | None = None,
    ) -> None:
        attrs = [
            f'x="{fmt(x)}"',
            f'y="{fmt(y)}"',
            f'width="{fmt(w)}"',
            f'height="{fmt(h)}"',
            f'fill="{escape_xml(fill)}"',
        ]
        if stroke != "none":
            attrs.append(f'stroke="{escape_xml(stroke)}"')
            attrs.append(f'stroke-width="{fmt(stroke_width or 1.5)}"')
        if rx > 0:
            attrs.append(f'rx="{fmt(rx)}"')
        if ry > 0:
            attrs.append(f'ry="{fmt(ry)}"')
        if opacity is not None:
            attrs.append(f'opacity="{fmt(opacity)}"')
        if dash:
            attrs.append(f'stroke-dasharray="{escape_xml(dash)}"')
        self._elements.append(f"<rect {' '.join(attrs)}/>")

    def circle(
        self,
        cx: float,
        cy: float,
        r: float,
        *,
        fill: str = "none",
        stroke: str = "none",
        stroke_width: float = 0,
        opacity: float | None = None,
        dash: str | None = None,
    ) -> None:
        attrs = [
            f'cx="{fmt(cx)}"',
            f'cy="{fmt(cy)}"',
            f'r="{fmt(r)}"',
            f'fill="{escape_xml(fill)}"',
        ]
        if stroke != "none":
            attrs.append(f'stroke="{escape_xml(stroke)}"')
            attrs.append(f'stroke-width="{fmt(stroke_width or 1.5)}"')
        if opacity is not None:
            attrs.append(f'opacity="{fmt(opacity)}"')
        if dash:
            attrs.append(f'stroke-dasharray="{escape_xml(dash)}"')
        self._elements.append(f"<circle {' '.join(attrs)}/>")

    def ellipse(
        self,
        cx: float,
        cy: float,
        rx: float,
        ry: float,
        *,
        fill: str = "none",
        stroke: str = "none",
        stroke_width: float = 0,
        opacity: float | None = None,
    ) -> None:
        attrs = [
            f'cx="{fmt(cx)}"',
            f'cy="{fmt(cy)}"',
            f'rx="{fmt(rx)}"',
            f'ry="{fmt(ry)}"',
            f'fill="{escape_xml(fill)}"',
        ]
        if stroke != "none":
            attrs.append(f'stroke="{escape_xml(stroke)}"')
            attrs.append(f'stroke-width="{fmt(stroke_width or 1.5)}"')
        if opacity is not None:
            attrs.append(f'opacity="{fmt(opacity)}"')
        self._elements.append(f"<ellipse {' '.join(attrs)}/>")

    def line(
        self,
        x1: float,
        y1: float,
        x2: float,
        y2: float,
        *,
        stroke: str,
        stroke_width: float = 2,
        dash: str | None = None,
        marker_end: str | None = None,
        marker_start: str | None = None,
    ) -> None:
        attrs = [
            f'x1="{fmt(x1)}"',
            f'y1="{fmt(y1)}"',
            f'x2="{fmt(x2)}"',
            f'y2="{fmt(y2)}"',
            f'stroke="{escape_xml(stroke)}"',
            f'stroke-width="{fmt(stroke_width)}"',
            'stroke-linecap="round"',
        ]
        if dash:
            attrs.append(f'stroke-dasharray="{escape_xml(dash)}"')
        if marker_end:
            attrs.append(f'marker-end="{escape_xml(marker_end)}"')
        if marker_start:
            attrs.append(f'marker-start="{escape_xml(marker_start)}"')
        self._elements.append(f"<line {' '.join(attrs)}/>")

    def polygon(
        self,
        points: Sequence[tuple[float, float]],
        *,
        fill: str = "none",
        stroke: str = "none",
        stroke_width: float = 2,
        opacity: float | None = None,
    ) -> None:
        pts_str = " ".join(f"{fmt(x)},{fmt(y)}" for x, y in points)
        attrs = [f'points="{pts_str}"', f'fill="{escape_xml(fill)}"']
        if stroke != "none":
            attrs.append(f'stroke="{escape_xml(stroke)}"')
            attrs.append(f'stroke-width="{fmt(stroke_width)}"')
            attrs.append('stroke-linejoin="round"')
        if opacity is not None:
            attrs.append(f'opacity="{fmt(opacity)}"')
        self._elements.append(f"<polygon {' '.join(attrs)}/>")

    def path(
        self,
        d: str,
        *,
        fill: str = "none",
        stroke: str = "none",
        stroke_width: float = 2,
        dash: str | None = None,
        marker_end: str | None = None,
        opacity: float | None = None,
    ) -> None:
        attrs = [f'd="{escape_xml(d)}"', f'fill="{escape_xml(fill)}"']
        if stroke != "none":
            attrs.append(f'stroke="{escape_xml(stroke)}"')
            attrs.append(f'stroke-width="{fmt(stroke_width)}"')
            attrs.append('stroke-linecap="round"')
            attrs.append('stroke-linejoin="round"')
        if dash:
            attrs.append(f'stroke-dasharray="{escape_xml(dash)}"')
        if marker_end:
            attrs.append(f'marker-end="{escape_xml(marker_end)}"')
        if opacity is not None:
            attrs.append(f'opacity="{fmt(opacity)}"')
        self._elements.append(f"<path {' '.join(attrs)}/>")

    def text(
        self,
        x: float,
        y: float,
        content: str,
        *,
        size: int = 16,
        weight: str = "600",
        fill: str | None = None,
        anchor: str = "middle",
        baseline: str = "middle",
        record_label: bool = True,
    ) -> None:
        text_val = content.strip()
        if not text_val:
            return
        if record_label:
            self.record_label(text_val)
        color = fill or self.palette.ink
        self._elements.append(
            f'<text x="{fmt(x)}" y="{fmt(y)}" font-family="{FONT_STACK}" '
            f'font-size="{size}" font-weight="{escape_xml(weight)}" fill="{escape_xml(color)}" '
            f'text-anchor="{escape_xml(anchor)}" dominant-baseline="{escape_xml(baseline)}">'
            f"{escape_xml(text_val)}</text>"
        )

    def render_header(self, title: str, *, badge: str = "") -> float:
        """Render the Learning Studio header strip and return the top Y coordinate for the content area."""
        p = self.palette
        header_h = 64.0
        self.rect(20, 16, self.width - 40, header_h, fill=p.surface, stroke=p.border, stroke_width=1.5, rx=12, ry=12)
        self.rect(20, 16, 8, header_h, fill=p.primary, rx=4, ry=4)
        self.text(46, 48, title, size=22, weight="700", fill=p.ink, anchor="start", record_label=True)
        if badge:
            badge_w = min(220.0, max(96.0, len(badge) * 10.5 + 28.0))
            bx = self.width - 36 - badge_w
            self.rect(bx, 30, badge_w, 36, fill=p.primary_soft, stroke=p.primary, stroke_width=1.2, rx=18, ry=18)
            self.text(bx + badge_w / 2, 48, badge, size=14, weight="700", fill=p.primary, anchor="middle", record_label=False)
        return 96.0

    def to_svg(self) -> str:
        defs_block = f"<defs>{''.join(self._defs)}</defs>" if self._defs else ""
        body = "\n  ".join(self._elements)
        return (
            f'<svg xmlns="{SVG_NS}" width="{self.width}" height="{self.height}" '
            f'viewBox="0 0 {self.width} {self.height}" role="img">\n'
            f"  {defs_block}\n"
            f"  {body}\n"
            f"</svg>"
        )
