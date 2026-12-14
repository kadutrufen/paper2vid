#!/usr/bin/env python3
"""Generate labeled 2x3 (6-frame) or 2x4 (8-frame) visual QA contact sheets per scene.

Samples each scene's entrance, resolved beat-trigger landing frames (trigger + 10 frames),
midpoint, and pre-exit frame, prints the exact anchor-word -> frame table (mirroring
`02_scripts/remotion_studio/src/utils/beatSync.ts`), and optionally builds a transition-cut sheet
plus lightweight EMPTY/DARK/BURNED frame diagnostics.
"""

from __future__ import annotations

import argparse
import io
import json
import math
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFont

SPLIT_RE = re.compile(r"[\s\u2014\u2013/]+")
EDGE_PUNCT_RE = re.compile(r"^[^a-z0-9%+.µμ<>=²-]+|[^a-z0-9%+.µμ<>=²-]+$", re.IGNORECASE)
MAJOR_SHIFT_TEMPLATES = {"gap_split", "figure_spotlight", "key_metrics", "outro"}


@dataclass
class IndexedToken:
    norm: str
    plain: str
    raw: str
    rel_frame: int
    abs_frame: int


@dataclass
class ResolvedBeat:
    scene_id: str
    scene_index: int
    element: str
    trigger_word: str | None
    occurrence: int
    rel_frame: int
    abs_frame: int
    matched: bool
    matched_raw: str


def normalize_beat_tokens(raw: str) -> list[str]:
    """Mirror `normalizeBeatTokens` in beatSync.ts for exact Python/Remotion frame parity."""
    cleaned = raw.replace("’", "'").replace("‘", "'").strip().lower()
    if not cleaned:
        return []
    tokens: list[str] = []
    for part in SPLIT_RE.split(cleaned):
        tok = EDGE_PUNCT_RE.sub("", part)
        tok = tok.rstrip(".")
        if tok:
            tokens.append(tok)
    return tokens


def index_scene_words(scene_timing: dict[str, Any]) -> list[IndexedToken]:
    start_frame = int(scene_timing["start_frame"])
    indexed: list[IndexedToken] = []
    for w in scene_timing.get("words", []):
        raw = str(w.get("word", ""))
        w_start = int(w.get("start_frame", start_frame))
        w_end = max(w_start + 1, int(w.get("end_frame", w_start + 1)))
        raw_parts = [p for p in SPLIT_RE.split(raw.replace("’", "'").replace("‘", "'").strip()) if p]
        total_chars = max(1, sum(len(p) for p in raw_parts))
        cursor = 0
        for p_idx, part in enumerate(raw_parts):
            tok = EDGE_PUNCT_RE.sub("", part.lower()).rstrip(".")
            if tok:
                frac = 0.0 if p_idx == 0 else cursor / total_chars
                abs_f = w_start + int(round(frac * (w_end - w_start)))
                rel_f = max(0, abs_f - start_frame)
                indexed.append(IndexedToken(norm=tok, plain=tok.replace("-", ""), raw=raw, rel_frame=rel_f, abs_frame=abs_f))
            cursor += len(part)
    return indexed


def match_trigger(
    indexed: list[IndexedToken],
    scene_start: int,
    scene_dur: int,
    trigger_word: str | None,
    occurrence: int,
    fallback_rel: int,
) -> tuple[int, int, bool, str]:
    max_rel = max(0, scene_dur - 8)
    fb = max(0, min(max_rel, fallback_rel))
    if not trigger_word:
        return fb, scene_start + fb, False, "(stagger fallback)"

    query = normalize_beat_tokens(trigger_word)
    if not query:
        return fb, scene_start + fb, False, "(empty cue)"
    query_plain = [q.replace("-", "") for q in query]
    qlen = len(query)

    hits: list[tuple[int, int, str]] = []
    for mode in ("norm", "plain"):
        target = query if mode == "norm" else query_plain
        for i in range(0, len(indexed) - qlen + 1):
            window = [indexed[i + k].norm if mode == "norm" else indexed[i + k].plain for k in range(qlen)]
            if window == target:
                raw_span = " ".join(indexed[i + k].raw for k in range(qlen))
                hits.append((indexed[i].rel_frame, indexed[i].abs_frame, raw_span))
        if hits:
            break

    # Secondary hyphen-split match (e.g., query "day ten" vs single token "day-ten")
    if not hits:
        joined_query = "".join(query_plain)
        for tok in indexed:
            if tok.plain == joined_query:
                hits.append((tok.rel_frame, tok.abs_frame, tok.raw))

    if not hits:
        return fb, scene_start + fb, False, "MISS -> fallback"

    idx = min(max(1, occurrence), len(hits)) - 1
    rel_f, abs_f, raw_span = hits[idx]
    if occurrence > len(hits):
        raw_span = f"{raw_span} (occ {len(hits)}/{occurrence})"
    rel_clamped = max(0, min(max_rel, rel_f))
    return rel_clamped, scene_start + rel_clamped, True, raw_span


def _bullet_trigger(entry: Any) -> tuple[str | None, int, str]:
    if isinstance(entry, dict):
        return entry.get("trigger_word"), int(entry.get("trigger_occurrence") or 1), str(entry.get("text", ""))
    return None, 1, str(entry)


def _short_label(text: str, limit: int = 24) -> str:
    head = text.split(":", 1)[0].split("—", 1)[0].strip()
    return head if len(head) <= limit else head[: limit - 1] + "…"


def resolve_scene_beats(scene_def: dict[str, Any], scene_timing: dict[str, Any]) -> list[ResolvedBeat]:
    sid = scene_def["id"]
    sidx = int(scene_timing["index"])
    s_start = int(scene_timing["start_frame"])
    s_dur = int(scene_timing["duration_frames"])
    template = scene_def["template"]
    indexed = index_scene_words(scene_timing)
    beats: list[ResolvedBeat] = []

    def resolve_list(
        items: list[tuple[str, str | None, int]],
        base_delay: int,
        step: int,
    ) -> list[ResolvedBeat]:
        out: list[ResolvedBeat] = []
        prev_rel = -3
        for idx, (el, trig, occ) in enumerate(items):
            fb = max(base_delay + idx * step, prev_rel + step if idx > 0 else base_delay)
            rel_f, abs_f, matched, raw = match_trigger(indexed, s_start, s_dur, trig, occ, fb)
            if rel_f <= prev_rel:
                rel_f = min(max(0, s_dur - 8), prev_rel + 3)
                abs_f = s_start + rel_f
            prev_rel = rel_f
            out.append(ResolvedBeat(sid, sidx, el, trig, occ, rel_f, abs_f, matched, raw))
        return out

    bullets = scene_def.get("bullets") or []
    metrics = scene_def.get("metrics") or []

    if template == "title_card":
        items = []
        for i, b in enumerate(bullets[:4]):
            tw, occ, txt = _bullet_trigger(b)
            items.append((f"pill[{i+1}] {_short_label(txt)}", tw, occ))
        beats.extend(resolve_list(items, base_delay=22, step=5))
    elif template == "sota_cards":
        items = []
        for i, b in enumerate(bullets[:4]):
            tw, occ, txt = _bullet_trigger(b)
            items.append((f"card[{i+1}] {_short_label(txt)}", tw, occ))
        beats.extend(resolve_list(items, base_delay=12, step=8))
    elif template == "gap_split":
        mid = max(1, math.ceil(len(bullets) / 2))
        left_items = []
        for i, b in enumerate(bullets[:mid]):
            tw, occ, txt = _bullet_trigger(b)
            left_items.append((f"gap_L[{i+1}] {_short_label(txt)}", tw, occ))
        left_beats = resolve_list(left_items, base_delay=16, step=8)
        beats.extend(left_beats)

        right_raw = bullets[mid:]
        right_items = []
        for i, b in enumerate(right_raw):
            tw, occ, txt = _bullet_trigger(b)
            right_items.append((f"shift_R[{i+1}] {_short_label(txt)}", tw, occ))
        right_first_fb = (left_beats[-1].rel_frame + 12) if left_beats else 24
        right_beats = resolve_list(right_items, base_delay=right_first_fb, step=8)

        shift_tw = scene_def.get("shift_trigger_word")
        shift_occ = int(scene_def.get("shift_trigger_occurrence") or 1)
        has_right_trig = any(b.trigger_word for b in right_beats)
        shift_fb = (max(10, right_beats[0].rel_frame - 6) if (right_beats and has_right_trig) else 22)
        s_rel, s_abs, s_matched, s_raw = match_trigger(indexed, s_start, s_dur, shift_tw, shift_occ, shift_fb)
        beats.append(ResolvedBeat(sid, sidx, "shift_arrow", shift_tw, shift_occ, s_rel, s_abs, s_matched, s_raw))
        beats.extend(right_beats)
        beats.sort(key=lambda b: b.rel_frame)
    elif template == "figure_spotlight":
        items = []
        for i, b in enumerate(bullets[:4]):
            tw, occ, txt = _bullet_trigger(b)
            items.append((f"rail[{i+1}] {_short_label(txt)}", tw, occ))
        beats.extend(resolve_list(items, base_delay=16, step=9))
        if scene_def.get("callout"):
            c_tw = scene_def.get("callout_trigger_word")
            c_occ = int(scene_def.get("callout_trigger_occurrence") or 1)
            c_rel, c_abs, c_matched, c_raw = match_trigger(indexed, s_start, s_dur, c_tw, c_occ, 24)
            beats.append(ResolvedBeat(sid, sidx, "callout_lock", c_tw, c_occ, c_rel, c_abs, c_matched, c_raw))
        beats.sort(key=lambda b: b.rel_frame)
    elif template == "key_metrics":
        items = []
        for i, m in enumerate(metrics[:4]):
            items.append(
                (
                    f"metric[{i+1}] {m.get('value', '')} ({_short_label(str(m.get('label', '')), 16)})",
                    m.get("trigger_word"),
                    int(m.get("trigger_occurrence") or 1),
                )
            )
        m_beats = resolve_list(items, base_delay=10, step=9)
        beats.extend(m_beats)
        note_items = []
        for i, b in enumerate(bullets[:3]):
            tw, occ, txt = _bullet_trigger(b)
            note_items.append((f"note[{i+1}] {_short_label(txt)}", tw, occ))
        note_base = (m_beats[-1].rel_frame + 12) if m_beats else 38
        beats.extend(resolve_list(note_items, base_delay=note_base, step=8))
    elif template == "outro":
        items = []
        for i, b in enumerate(bullets[:3]):
            tw, occ, txt = _bullet_trigger(b)
            items.append((f"row[{i+1}] {_short_label(txt)}", tw, occ))
        beats.extend(resolve_list(items, base_delay=12, step=8))

    return beats


def resolve_transition_name(scene_def: dict[str, Any] | None, index: int) -> str:
    if index == 0:
        return "open"
    if scene_def and scene_def.get("transition"):
        return str(scene_def["transition"])
    if scene_def and scene_def.get("template") in MAJOR_SHIFT_TEMPLATES:
        return "bloom_flash"
    return "slide_pan"


def find_ffmpeg_bin(name: str) -> str:
    py_bin = str(Path(sys.executable).resolve().parent)
    exe = shutil.which(name, path=f"{py_bin}:/usr/bin:/bin") or shutil.which(name)
    if not exe:
        raise RuntimeError(f"Could not find `{name}` on PATH.")
    return exe


def extract_frame_rgb(ffmpeg: str, video: Path, frame_idx: int, fps: float, total_frames: int) -> Image.Image:
    clamped = max(0, min(total_frames - 1, frame_idx))
    for back in range(4):
        ts = max(0.0, (clamped - back) / fps)
        proc = subprocess.run(
            [
                ffmpeg,
                "-v",
                "error",
                "-ss",
                f"{ts:.5f}",
                "-i",
                str(video),
                "-frames:v",
                "1",
                "-f",
                "image2pipe",
                "-vcodec",
                "png",
                "-",
            ],
            capture_output=True,
        )
        if proc.returncode == 0 and proc.stdout:
            return Image.open(io.BytesIO(proc.stdout)).convert("RGB")
    return Image.new("RGB", (480, 270), (140, 20, 20))


def load_font(size: int, mono: bool = True) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = (
        [
            "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationMono-Bold.ttf",
        ]
        if mono
        else [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        ]
    )
    for path in candidates:
        if Path(path).is_file():
            return ImageFont.truetype(path, size=size)
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def pick_scene_samples(
    scene_timing: dict[str, Any],
    beats: list[ResolvedBeat],
    num_tiles: int,
) -> list[tuple[int, str]]:
    s_start = int(scene_timing["start_frame"])
    s_end = int(scene_timing["end_frame"]) - 1
    s_idx = int(scene_timing["index"])
    s_dur = max(1, s_end - s_start + 1)

    def clamp_f(f: int) -> int:
        return max(s_start, min(s_end, f))

    selected: dict[int, str] = {}

    def add_pick(frame_idx: int, label: str, min_sep: int = 4) -> bool:
        f = clamp_f(frame_idx)
        for existing in list(selected.keys()):
            if abs(existing - f) < min_sep:
                return False
        selected[f] = label
        return True

    # 1. Entrance (exact frame 0 on scene 0 to verify non-black player thumbnail)
    enter_f = s_start if s_idx == 0 else clamp_f(s_start + 14)
    add_pick(enter_f, "THUMB/f0" if s_idx == 0 else "ENTER+14", min_sep=1)

    # 2. Pre-exit fully settled hold frame
    add_pick(clamp_f(s_end - 14), "PRE-EXIT", min_sep=6)

    # 3. Every explicit beat cue sampled at trigger + 10 frames (post-ease-out reveal visibility)
    explicit_beats = [b for b in beats if b.trigger_word]
    active_beats = explicit_beats if explicit_beats else beats
    if active_beats and len(selected) < num_tiles:
        # Keep evenly subsampled subset if there are more cues than open slots
        open_slots = max(1, num_tiles - len(selected) - 1) if len(active_beats) > (num_tiles - len(selected)) else len(active_beats)
        chosen_beats = (
            active_beats
            if len(active_beats) <= (num_tiles - len(selected))
            else [active_beats[int(round(k * (len(active_beats) - 1) / max(1, open_slots - 1)))] for k in range(open_slots)]
        )
        for b in chosen_beats:
            if len(selected) >= num_tiles:
                break
            tag_word = b.trigger_word if b.trigger_word else b.element.split()[0]
            if len(tag_word) > 13:
                tag_word = tag_word[:12] + "…"
            prefix = "LOCK" if b.element == "callout_lock" else ("SHIFT" if b.element == "shift_arrow" else "BEAT")
            add_pick(clamp_f(b.abs_frame + 10), f"{prefix}:{tag_word}+10", min_sep=5)

    # 4. Pre-first-beat confirmation tile (shows card/callout starts hidden before its cue!)
    if active_beats and len(selected) < num_tiles:
        first_b = active_beats[0]
        if first_b.rel_frame >= 28:
            add_pick(clamp_f(first_b.abs_frame - 6), "PRE-BEAT", min_sep=6)

    # 5. Scene midpoint
    if len(selected) < num_tiles:
        add_pick(clamp_f(s_start + s_dur // 2), "MID", min_sep=6)

    # 6. Early post-cut / transition frame on non-opening scenes if a slot remains
    if s_idx > 0 and len(selected) < num_tiles:
        add_pick(clamp_f(s_start + 1), "CUT+1", min_sep=4)

    # 7. Fill remaining slots inside the widest uncovered frame gap
    guard = 0
    while len(selected) < num_tiles and guard < 32:
        guard += 1
        ordered = sorted(selected.keys())
        best_gap = -1
        best_mid = s_start
        for a, b in zip(ordered, ordered[1:]):
            if b - a > best_gap:
                best_gap = b - a
                best_mid = (a + b) // 2
        if best_gap <= 2:
            break
        add_pick(best_mid, "FILL", min_sep=1)

    return sorted(selected.items(), key=lambda item: item[0])[:num_tiles]


def frame_luma_flags(img: Image.Image, allow_white_pct: float = 68.0) -> list[str]:
    gray = np.asarray(img.convert("L").resize((320, 180)), dtype=np.float32)
    std = float(gray.std())
    p9998 = float(np.percentile(gray, 99.98))
    white_pct = float((gray >= 250).mean() * 100.0)
    flags: list[str] = []
    if std < 4.0:
        flags.append(f"EMPTY(std={std:.1f})")
    elif p9998 < 90.0:
        flags.append(f"DARK(top={p9998:.0f})")
    if white_pct > allow_white_pct:
        flags.append(f"BURNED({white_pct:.1f}%)")
    return flags


def compose_sheet(
    title: str,
    tiles: list[tuple[Image.Image, str, list[str]]],
    cols: int,
    tile_w: int,
) -> Image.Image:
    rows = max(1, math.ceil(len(tiles) / cols))
    aspect = tiles[0][0].height / max(1, tiles[0][0].width)
    tile_h = int(round(tile_w * aspect))
    pad = 8
    header_h = 38
    label_h = 24
    cell_h = tile_h + label_h

    canvas = Image.new("RGB", (pad + cols * (tile_w + pad), header_h + pad + rows * (cell_h + pad)), (14, 18, 28))
    draw = ImageDraw.Draw(canvas)
    f_head = load_font(16, mono=True)
    f_lbl = load_font(13, mono=True)

    draw.rectangle([0, 0, canvas.width, header_h], fill=(8, 12, 20))
    draw.line([(0, header_h - 1), (canvas.width, header_h - 1)], fill=(52, 211, 153), width=2)
    draw.text((12, 10), title, fill=(241, 245, 249), font=f_head)

    for idx, (im, label, flags) in enumerate(tiles):
        r, c = divmod(idx, cols)
        x = pad + c * (tile_w + pad)
        y = header_h + pad + r * (cell_h + pad)
        bar_fill = (120, 24, 38) if flags else (20, 27, 42)
        draw.rectangle([x, y, x + tile_w, y + label_h], fill=bar_fill)
        full_label = f"{label}  !{','.join(flags)}" if flags else label
        draw.text((x + 7, y + 4), full_label[:62], fill=(254, 240, 138) if not flags else (255, 228, 230), font=f_lbl)
        resized = im.resize((tile_w, tile_h), Image.Resampling.LANCZOS)
        canvas.paste(resized, (x, y + label_h))
        draw.rectangle([x, y, x + tile_w - 1, y + cell_h - 1], outline=(51, 65, 85), width=1)
    return canvas


def main() -> None:
    parser = argparse.ArgumentParser(description="Render labeled 2x3 or 2x4 QA contact sheets for each video scene.")
    parser.add_argument("--video", required=True, type=Path, help="Rendered explainer MP4 file.")
    parser.add_argument("--timing", required=True, type=Path, help="Aligned timing.json file.")
    parser.add_argument("--out-dir", required=True, type=Path, help="Directory where contact sheet PNGs are saved.")
    parser.add_argument(
        "--storyboard",
        type=Path,
        default=None,
        help="Optional storyboard.json (auto-detected next to timing.json when omitted) to sample beat trigger frames.",
    )
    parser.add_argument("--frames", type=int, choices=[6, 8], default=8, help="Tiles per scene sheet: 6 (2x3) or 8 (2x4).")
    parser.add_argument("--tile-width", type=int, default=480, help="Tile width in pixels (default: 480).")
    parser.add_argument("--transitions", action="store_true", help="Also write sheet_00_transitions.png covering scene cuts.")
    args = parser.parse_args()

    video = args.video.expanduser().resolve()
    timing_path = args.timing.expanduser().resolve()
    out_dir = args.out_dir.expanduser().resolve()
    if not video.is_file():
        raise FileNotFoundError(f"Video not found: {video}")
    if not timing_path.is_file():
        raise FileNotFoundError(f"timing.json not found: {timing_path}")

    sb_path = args.storyboard.expanduser().resolve() if args.storyboard else (timing_path.parent / "storyboard.json")
    storyboard: dict[str, Any] | None = (
        json.loads(sb_path.read_text(encoding="utf-8")) if sb_path.is_file() else None
    )
    scene_defs = {s["id"]: s for s in storyboard.get("scenes", [])} if storyboard else {}

    timing = json.loads(timing_path.read_text(encoding="utf-8"))
    fps = float(timing.get("fps", 30))
    total_frames = int(timing.get("total_frames", round(float(timing.get("total_duration_sec", 1)) * fps)))
    ffmpeg = find_ffmpeg_bin("ffmpeg")
    out_dir.mkdir(parents=True, exist_ok=True)
    cols = 4 if args.frames == 8 else 3

    all_beats: list[ResolvedBeat] = []
    flagged_total = 0

    for sc in timing.get("scenes", []):
        sid = sc["id"]
        sidx = int(sc["index"])
        s_start = int(sc["start_frame"])
        s_end = int(sc["end_frame"])
        s_def = scene_defs.get(sid)
        beats = resolve_scene_beats(s_def, sc) if s_def else []
        all_beats.extend(beats)

        picks = pick_scene_samples(sc, beats, num_tiles=args.frames)
        tiles: list[tuple[Image.Image, str, list[str]]] = []
        for abs_f, tag in picks:
            im = extract_frame_rgb(ffmpeg, video, abs_f, fps, total_frames)
            flags = frame_luma_flags(im)
            if flags:
                flagged_total += 1
            rel_f = abs_f - s_start
            lbl = f"f{abs_f} (+{rel_f:03d}) {abs_f / fps:5.2f}s | {tag}"
            tiles.append((im, lbl, flags))

        trans = resolve_transition_name(s_def, sidx)
        cam = (s_def.get("camera_motion") or "auto") if s_def else "auto"
        header = (
            f"Scene {sidx + 1:02d} · {sid} [{sc.get('template', '?')}]   "
            f"frames {s_start}..{s_end} ({sc.get('duration_sec', 0):.2f}s)   "
            f"in={trans}  cam={cam}"
        )
        sheet = compose_sheet(header, tiles, cols=cols, tile_w=args.tile_width)
        out_path = out_dir / f"sheet_{sidx + 1:02d}_{sid}.png"
        sheet.save(out_path, optimize=True)
        print(f"[contact_sheet] Wrote {out_path} ({len(tiles)} tiles)")

    if args.transitions and len(timing.get("scenes", [])) > 1:
        t_tiles: list[tuple[Image.Image, str, list[str]]] = []
        for sc in timing["scenes"][1:]:
            sidx = int(sc["index"])
            sid = sc["id"]
            sf = int(sc["start_frame"])
            trans = resolve_transition_name(scene_defs.get(sid), sidx)
            for delta in (0, 3):
                f = max(0, min(total_frames - 1, sf + delta))
                im = extract_frame_rgb(ffmpeg, video, f, fps, total_frames)
                flags = frame_luma_flags(im)
                t_tiles.append((im, f"S{sidx}->{sidx+1} {trans} f{f} ({delta:+d}f)", flags))
        t_sheet = compose_sheet(
            f"Scene Transitions QA ({len(timing['scenes']) - 1} cuts: peak +0f and settle +3f)",
            t_tiles,
            cols=4,
            tile_w=args.tile_width,
        )
        t_out = out_dir / "sheet_00_transitions.png"
        t_sheet.save(t_out, optimize=True)
        print(f"[contact_sheet] Wrote {t_out} ({len(t_tiles)} tiles)")

    if all_beats:
        print("\n=== Resolved Beat-Frame Table ===")
        print(f"{'Scene':<16} {'Element':<34} {'Anchor':<18} {'Occ':>3} {'Rel':>5} {'Abs':>5}  Status")
        print("-" * 102)
        misses = 0
        for b in all_beats:
            anc = b.trigger_word or "—"
            status = f"OK ({b.matched_raw})" if b.matched else b.matched_raw
            if b.trigger_word and not b.matched:
                misses += 1
            print(f"{b.scene_id:<16} {b.element:<34} {anc:<18} {b.occurrence:>3} +{b.rel_frame:>4} {b.abs_frame:>5}  {status}")
        print(f"Total beats: {len(all_beats)} | Missed explicit triggers: {misses} | Flagged tiles: {flagged_total}")


if __name__ == "__main__":
    main()
