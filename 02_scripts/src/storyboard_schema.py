#!/usr/bin/env python3
"""Stage 2: Pydantic schema, validator, schema exporter, and optional legacy Ollama helper for storyboard.json."""

from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import (
    DEFAULT_CHATTERBOX_CFG_WEIGHT,
    DEFAULT_CHATTERBOX_EXAGGERATION,
    DEFAULT_TTS_BACKEND,
    DEFAULT_VOICE,
)

SceneTemplate = Literal[
    "title_card",
    "sota_cards",
    "gap_split",
    "figure_spotlight",
    "key_metrics",
    "outro",
]
TTSBackendName = Literal["kokoro", "chatterbox", "f5"]
TransitionType = Literal["bloom_flash", "zoom_push", "slide_pan", "cross_fade"]
CameraMotionType = Literal["slow_push", "drift_pan", "focus_zoom", "none"]

HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")


class BulletItem(BaseModel):
    """Structured bullet card/row entry supporting optional word-exact beat sync."""

    text: str = Field(..., min_length=1, description="Bullet text (optionally 'Short Label: concise detail').")
    trigger_word: str | None = Field(
        default=None,
        min_length=1,
        max_length=80,
        description="Optional word or short phrase matched case-insensitively against timing.json words in this scene.",
    )
    trigger_occurrence: int = Field(
        default=1,
        ge=1,
        description="1-based match occurrence when trigger_word appears multiple times in the scene.",
    )

    @field_validator("text")
    @classmethod
    def strip_text(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Bullet text cannot be blank.")
        return cleaned

    @field_validator("trigger_word")
    @classmethod
    def strip_trigger(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


BulletEntry = str | BulletItem


class MetricItem(BaseModel):
    """Single quantitative result displayed in a key_metrics card."""

    label: str = Field(..., min_length=1, max_length=64, description="Short metric name, e.g. 'Top-1 Accuracy'.")
    value: str = Field(..., min_length=1, max_length=24, description="Hero figure string, e.g. '94.2%' or '3.8x'.")
    delta: str | None = Field(default=None, max_length=32, description="Optional comparison delta, e.g. '+6.4% vs SOTA'.")
    context: str | None = Field(default=None, max_length=110, description="Optional brief explanation or benchmark.")
    trigger_word: str | None = Field(
        default=None,
        min_length=1,
        max_length=80,
        description="Optional spoken anchor word/phrase starting this metric reveal and numeric count-up.",
    )
    trigger_occurrence: int = Field(
        default=1,
        ge=1,
        description="1-based match occurrence when trigger_word appears multiple times in the scene.",
    )

    @field_validator("trigger_word")
    @classmethod
    def strip_trigger(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class Scene(BaseModel):
    """Single ordered visual + narrated segment in the explainer video."""

    id: str = Field(..., min_length=1, max_length=48, description="Unique slug identifier for the scene.")
    template: SceneTemplate = Field(..., description="Remotion layout template name.")
    kicker: str | None = Field(
        default=None,
        max_length=40,
        description="Optional short uppercase badge displayed above the headline.",
    )
    narration: str = Field(
        ...,
        min_length=1,
        description="Canonical spoken narration (keep exact scientific spelling; pronunciation_map rewrites TTS input only).",
    )
    headline: str = Field(..., min_length=1, max_length=120, description="Concise display headline shown on screen.")
    subheadline: str | None = Field(default=None, max_length=180, description="Optional supporting line.")
    bullets: list[BulletEntry] = Field(
        default_factory=list,
        description=(
            "Bullet strings (or {text, trigger_word, trigger_occurrence} objects for word-exact sync) for "
            "title_card pills, sota_cards, gap_split (first half=gap vs second half=shift), figure_spotlight sidebar, "
            "key_metrics notes, or outro takeaways."
        ),
    )
    shift_trigger_word: str | None = Field(
        default=None,
        min_length=1,
        max_length=80,
        description="Optional anchor word/phrase firing the central divider arrow and right-pane shift in gap_split.",
    )
    shift_trigger_occurrence: int = Field(
        default=1,
        ge=1,
        description="1-based occurrence index for shift_trigger_word in gap_split.",
    )
    metrics: list[MetricItem] = Field(
        default_factory=list,
        description="Quantitative cards used by key_metrics.",
    )
    figure_path: str | None = Field(
        default=None,
        description="Optional path to an extracted or cropped PNG/JPG figure (relative to paper results dir, storyboard dir, or repo root).",
    )
    figure_caption: str | None = Field(default=None, max_length=200, description="Optional clean caption below figure.")
    callout: str | None = Field(
        default=None,
        max_length=120,
        description="Optional short callout annotation overlaid on figure_spotlight.",
    )
    callout_point: tuple[float, float] | None = Field(
        default=None,
        description="Optional normalized [x, y] anchor (0.0-1.0) inside the figure viewport for the callout reticle.",
    )
    callout_trigger_word: str | None = Field(
        default=None,
        min_length=1,
        max_length=80,
        description="Optional anchor word/phrase revealing the figure_spotlight beacon, leader line, KEY INSIGHT pill, and focus zoom.",
    )
    callout_trigger_occurrence: int = Field(
        default=1,
        ge=1,
        description="1-based occurrence index for callout_trigger_word in figure_spotlight.",
    )
    transition: TransitionType | None = Field(
        default=None,
        description="Optional incoming transition ('bloom_flash', 'zoom_push', 'slide_pan', 'cross_fade'). Defaults to 'bloom_flash' on major narrative shifts.",
    )
    camera_motion: CameraMotionType | None = Field(
        default=None,
        description="Optional continuous scene camera preset ('slow_push', 'drift_pan', 'focus_zoom', 'none').",
    )
    highlight_terms: list[str] = Field(
        default_factory=list,
        description="Important words or short phrases to highlight visually in text and captions.",
    )
    tts_backend: TTSBackendName | None = Field(
        default=None,
        description="Optional per-scene TTS backend override ('kokoro', 'chatterbox', or 'f5').",
    )
    voice: str | None = Field(
        default=None,
        description="Optional per-scene Kokoro voice ID or weighted blend (e.g. 'bm_george' or 'af_heart:0.65,af_bella:0.35').",
    )
    voice_ref: str | None = Field(
        default=None,
        description="Optional per-scene path to a 10-15s reference WAV (e.g. '01_data/voices/ref.wav') for zero-shot GPU voice cloning.",
    )
    exaggeration: float | None = Field(
        default=None,
        ge=0.0,
        le=2.0,
        description=f"Optional per-scene Chatterbox expressiveness override (pipeline default: {DEFAULT_CHATTERBOX_EXAGGERATION:.2f}, typical 0.40-0.70).",
    )
    cfg_weight: float | None = Field(
        default=None,
        ge=0.0,
        le=1.0,
        description=f"Optional per-scene Chatterbox CFG/pacing weight override (pipeline default: {DEFAULT_CHATTERBOX_CFG_WEIGHT:.2f}, lower = more deliberate/expressive).",
    )
    speed: float | None = Field(
        default=None,
        ge=0.6,
        le=1.5,
        description="Optional per-scene speech speed multiplier override.",
    )
    lang: str | None = Field(
        default=None,
        description="Optional per-scene Kokoro language code override (e.g. 'en-us', 'en-gb'). Auto-detected when omitted.",
    )

    @field_validator("id")
    @classmethod
    def validate_id(cls, value: str) -> str:
        cleaned = re.sub(r"[^a-zA-Z0-9_-]+", "_", value.strip()).strip("_")
        if not cleaned:
            raise ValueError("Scene id must contain at least one alphanumeric character.")
        return cleaned

    @field_validator("narration", "headline")
    @classmethod
    def strip_required(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field cannot be blank.")
        return cleaned

    @field_validator("shift_trigger_word", "callout_trigger_word")
    @classmethod
    def strip_optional_trigger(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None

    @field_validator("callout_point")
    @classmethod
    def validate_callout_point(cls, value: tuple[float, float] | None) -> tuple[float, float] | None:
        if value is None:
            return None
        x, y = value
        if not (0.0 <= x <= 1.0 and 0.0 <= y <= 1.0):
            raise ValueError("callout_point coordinates must lie within [0.0, 1.0].")
        return (round(float(x), 4), round(float(y), 4))


class Storyboard(BaseModel):
    """Top-level storyboard driving TTS audio synthesis and Remotion rendering."""

    title: str = Field(..., min_length=1, max_length=180, description="Paper or video title.")
    authors_short: str = Field(..., min_length=1, max_length=100, description="Short citation author line, e.g. 'Doe et al.'.")
    year: int = Field(..., ge=1900, le=2100, description="Publication year.")
    venue: str | None = Field(default=None, max_length=80, description="Optional journal, conference, or preprint tag.")
    accent_color: str = Field(default="#38BDF8", description="Primary accent hex color (#RRGGBB).")
    secondary_color: str = Field(default="#A78BFA", description="Secondary accent hex color (#RRGGBB) for ambient glow.")
    tts_backend: TTSBackendName = Field(
        default=DEFAULT_TTS_BACKEND,
        description="TTS synthesis backend ('kokoro' fast CPU default, 'chatterbox' expressive GPU sidecar, or 'f5').",
    )
    voice: str = Field(
        default=DEFAULT_VOICE,
        description=(
            f"Kokoro-82M voice ID or weighted blend (default: '{DEFAULT_VOICE}', auto-selecting en-us; "
            "shortlist: 'af_heart', 'af_bella', 'af_heart:0.65,af_bella:0.35', 'am_fenrir:0.6,bm_george:0.4')."
        ),
    )
    voice_ref: str | None = Field(
        default=None,
        description="Optional default path to a 10-15s reference WAV inside 01_data/voices/ for zero-shot GPU TTS cloning.",
    )
    exaggeration: float | None = Field(
        default=None,
        ge=0.0,
        le=2.0,
        description=f"Optional default Chatterbox expressiveness control (pipeline default: {DEFAULT_CHATTERBOX_EXAGGERATION:.2f}, typical 0.40-0.70).",
    )
    cfg_weight: float | None = Field(
        default=None,
        ge=0.0,
        le=1.0,
        description=f"Optional default Chatterbox CFG/pacing guidance weight (pipeline default: {DEFAULT_CHATTERBOX_CFG_WEIGHT:.2f}, typical 0.35-0.55).",
    )
    speed: float = Field(default=1.0, ge=0.6, le=1.5, description="Default speech speed multiplier.")
    lang: str | None = Field(
        default=None,
        description="Optional default Kokoro language code ('en-us' or 'en-gb'). Auto-inferred from primary voice prefix when omitted.",
    )
    pronunciation_map: dict[str, str] = Field(
        default_factory=dict,
        description="Paper-specific TTS phonetic overrides merged atop 01_data/pronunciation.json (captions keep exact scientific spelling).",
    )
    scenes: list[Scene] = Field(..., min_length=1, max_length=20, description="Ordered sequence of explainer scenes.")

    @field_validator("accent_color", "secondary_color")
    @classmethod
    def validate_hex(cls, value: str) -> str:
        v = value.strip()
        if not HEX_COLOR_RE.match(v):
            raise ValueError(f"Expected 6-digit hex color '#RRGGBB', got '{value}'.")
        return v.upper()

    @model_validator(mode="after")
    def validate_unique_scene_ids(self) -> "Storyboard":
        seen: set[str] = set()
        for scene in self.scenes:
            if scene.id in seen:
                raise ValueError(f"Duplicate scene id detected: '{scene.id}'.")
            seen.add(scene.id)
        return self


def load_storyboard(path: Path) -> Storyboard:
    """Read and validate a storyboard JSON file."""
    raw = path.expanduser().resolve().read_text(encoding="utf-8")
    return Storyboard.model_validate_json(raw)


def save_storyboard(storyboard: Storyboard, path: Path) -> None:
    """Write a validated storyboard as formatted JSON."""
    path = path.expanduser().resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(storyboard.model_dump_json(indent=2) + "\n", encoding="utf-8")


def export_json_schema(path: Path) -> Path:
    """Write the Storyboard JSON Schema to disk."""
    path = path.expanduser().resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(Storyboard.model_json_schema(), indent=2) + "\n", encoding="utf-8")
    return path


def _build_paper_digest(extracted: dict, max_chars: int = 14000) -> str:
    parts = [
        f"TITLE: {extracted.get('title', '')}",
        f"AUTHORS_RAW: {extracted.get('authors_raw', '')}",
        f"YEAR: {extracted.get('year', '')}",
        f"ABSTRACT:\n{extracted.get('abstract', '')}",
    ]
    figures = extracted.get("figures", [])
    if figures:
        fig_lines = [
            f"- {f['path']} (page {f['page']}, {f['width']}x{f['height']}): {f.get('caption') or 'No caption detected'}"
            for f in figures[:10]
        ]
        parts.append("AVAILABLE FIGURES:\n" + "\n".join(fig_lines))

    section_chunks: list[str] = []
    budget = max_chars - sum(len(p) for p in parts)
    for sec in extracted.get("sections", []):
        if sec.get("is_references"):
            continue
        heading = sec.get("heading", "")
        text = sec.get("text", "")
        if not text or heading.lower() == "abstract":
            continue
        snippet = text[:2000]
        chunk = f"## {heading}\n{snippet}"
        if budget - len(chunk) < 0:
            break
        section_chunks.append(chunk)
        budget -= len(chunk)

    if section_chunks:
        parts.append("SECTIONS:\n" + "\n\n".join(section_chunks))
    return "\n\n".join(parts)


def generate_storyboard_with_ollama(
    extracted_path: Path,
    model: str = "llama3.1:8b",
    ollama_url: str = "http://localhost:11434",
    accent_color: str = "#38BDF8",
    voice: str = DEFAULT_VOICE,
    target_words: int = 360,
) -> Storyboard:
    """Optional offline helper: draft a storyboard via a local Ollama server."""
    extracted = json.loads(extracted_path.expanduser().resolve().read_text(encoding="utf-8"))
    digest = _build_paper_digest(extracted)
    valid_fig_paths = {f["path"] for f in extracted.get("figures", [])}

    system_prompt = (
        "You are a science communicator writing punchy, accurate 2-3 minute explainer videos "
        "in the crisp, analytical, engaging narration style of AI Revolution and Promptosaur. "
        "Return ONLY valid JSON conforming strictly to the requested schema. "
        "Ground every claim and number strictly in the supplied manuscript digest; never fabricate metrics or figure paths."
    )
    user_prompt = (
        f"Create a 6-to-8 scene explainer storyboard totaling roughly {target_words} spoken words "
        f"(about 2 to 2.5 minutes at natural speaking cadence).\n"
        f"Use accent_color='{accent_color}' and voice='{voice}'.\n"
        "Cover: title_card, sota_cards (3 bullets), gap_split (4 bullets), 1-2 figure_spotlight scenes "
        "(using ONLY exact paths from AVAILABLE FIGURES), key_metrics (3-4 MetricItem entries), and outro.\n"
        "Include a paper-specific pronunciation_map for unusual acronyms or symbols.\n\n"
        f"{digest}"
    )

    payload = {
        "model": model,
        "stream": False,
        "format": Storyboard.model_json_schema(),
        "options": {"temperature": 0.25},
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }

    endpoint = ollama_url.rstrip("/") + "/api/chat"
    req = urllib.request.Request(
        endpoint,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=300) as resp:
            body = json.loads(resp.read().decode("utf-8"))
    except urllib.error.URLError as exc:
        raise RuntimeError(
            f"Could not reach local Ollama server at {endpoint}: {exc}. "
            "Prefer authoring storyboard.json directly via the AGY Director workflow (03_docs/director_workflow.md), "
            f"or start Ollama with `ollama serve` and pull `{model}`."
        ) from exc

    content = body.get("message", {}).get("content", "")
    if not content:
        raise RuntimeError(f"Ollama returned an empty response payload: {body}")

    storyboard = Storyboard.model_validate_json(content)
    fallback_figs = list(valid_fig_paths)
    for scene in storyboard.scenes:
        if scene.figure_path and valid_fig_paths and scene.figure_path not in valid_fig_paths:
            print(
                f"[storyboard_schema] Warning: unknown figure_path '{scene.figure_path}' in scene '{scene.id}'; fixing.",
                file=sys.stderr,
            )
            scene.figure_path = fallback_figs[0] if scene.template == "figure_spotlight" else None
    return storyboard


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate, export schema for, or optionally Ollama-draft storyboard.json.")
    parser.add_argument("--validate", type=Path, default=None, help="Path to an existing storyboard.json to validate.")
    parser.add_argument("--print-schema", action="store_true", help="Print the Storyboard JSON Schema to stdout.")
    parser.add_argument("--export-schema", type=Path, default=None, help="Export the Storyboard JSON Schema to a file.")
    parser.add_argument("--use-ollama", action="store_true", help="Optional fallback: draft storyboard via local Ollama.")
    parser.add_argument("--extracted", type=Path, default=None, help="Path to paper_extracted.json (for --use-ollama).")
    parser.add_argument("--output", type=Path, default=None, help="Output path for generated storyboard.json.")
    parser.add_argument("--model", default="llama3.1:8b", help="Ollama model name (default: llama3.1:8b).")
    parser.add_argument("--ollama-url", default="http://localhost:11434", help="Local Ollama base URL.")
    parser.add_argument("--accent-color", default="#38BDF8", help="Primary hex accent color.")
    parser.add_argument("--voice", default=DEFAULT_VOICE, help=f"Kokoro voice ID or blend (default: {DEFAULT_VOICE}).")
    args = parser.parse_args()

    if args.export_schema:
        out = export_json_schema(args.export_schema)
        print(f"[storyboard_schema] Exported schema -> {out}")
        return

    if args.print_schema:
        print(json.dumps(Storyboard.model_json_schema(), indent=2))
        return

    if args.validate:
        sb = load_storyboard(args.validate)
        total_words = sum(len(s.narration.split()) for s in sb.scenes)
        templates = ", ".join(s.template for s in sb.scenes)
        print(
            f"[storyboard_schema] Valid storyboard: '{sb.title}' "
            f"({len(sb.scenes)} scenes [{templates}], ~{total_words} words, voice={sb.voice}, accent={sb.accent_color})"
        )
        return

    if args.use_ollama:
        if not args.extracted:
            parser.error("--use-ollama requires --extracted <paper_extracted.json>.")
        out_path = args.output or (args.extracted.expanduser().resolve().parent / "storyboard.json")
        sb = generate_storyboard_with_ollama(
            extracted_path=args.extracted,
            model=args.model,
            ollama_url=args.ollama_url,
            accent_color=args.accent_color,
            voice=args.voice,
        )
        save_storyboard(sb, out_path)
        total_words = sum(len(s.narration.split()) for s in sb.scenes)
        print(f"[storyboard_schema] Generated {out_path} ({len(sb.scenes)} scenes, ~{total_words} words)")
        return

    parser.print_help()


if __name__ == "__main__":
    main()
