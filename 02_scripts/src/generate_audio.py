#!/usr/bin/env python3
"""Stage 3: Synthesize scene narration via pluggable TTS backends (`kokoro` CPU default or isolated
GPU `chatterbox`/`f5` worker), apply TTS-only pronunciation overrides with canonical caption
restoration, master with two-pass -16 LUFS loudnorm, and align word timestamps via faster-whisper."""

from __future__ import annotations

import argparse
import ctypes
import difflib
import json
import re
import subprocess
import sys
import tempfile
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np
import soundfile as sf
from faster_whisper import WhisperModel
from kokoro_onnx import Kokoro

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import (
    DATA_DIR,
    DEFAULT_BGM_DUCK_DB,
    DEFAULT_CHATTERBOX_CFG_WEIGHT,
    DEFAULT_CHATTERBOX_EXAGGERATION,
    DEFAULT_FPS,
    DEFAULT_LEAD_SEC,
    DEFAULT_MODEL_DIR,
    DEFAULT_PAUSE_SEC,
    DEFAULT_PRONUNCIATION_PATH,
    DEFAULT_SAMPLE_RATE,
    DEFAULT_TAIL_SEC,
    DEFAULT_TARGET_LRA,
    DEFAULT_TARGET_LUFS,
    DEFAULT_TARGET_TP,
    DEFAULT_VOICE,
    DEFAULT_VOICES_DIR,
    DEFAULT_WHISPER_MODEL,
    PROJECT_ROOT,
)
from src.storyboard_schema import load_storyboard
from src.tts_backends import (
    SceneSynthesisRequest,
    chunk_text_for_backend,
    create_tts_backend,
    find_ffmpeg,
    infer_lang_for_voice,
    normalize_scene_rms,
    parse_voice_spec,
    resample_audio,
    resolve_voice_style,
    trim_edge_silence,
)

__all__ = [
    "apply_pronunciation_map",
    "check_transcript_fidelity",
    "find_ffmpeg",
    "generate_audio_and_timing",
    "infer_lang_for_voice",
    "load_pronunciation_map",
    "master_loudnorm",
    "mix_bgm",
    "parse_voice_spec",
    "resample_audio",
    "resolve_voice_style",
    "synthesize_text",
]

LOUDNORM_JSON_RE = re.compile(r"\{[^{}]*\"input_i\"[^{}]*\}", re.DOTALL)
OUTER_PUNCT_RE = re.compile(r"^([^A-Za-z0-9%+µμ<>]*)(.*?)([^A-Za-z0-9%µμ<>]*)$")

_SANITY_STOPWORDS = frozenset(
    {
        "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "has", "have",
        "in", "is", "it", "its", "of", "on", "or", "that", "the", "this", "to", "was",
        "were", "with", "so", "yet", "now", "too",
    }
)
_NUMBER_WORD_MAP = {
    "zero": "0", "one": "1", "two": "2", "three": "3", "four": "4", "five": "5",
    "six": "6", "seven": "7", "eight": "8", "nine": "9", "ten": "10",
    "eleven": "11", "twelve": "12", "thirteen": "13", "fourteen": "14", "fifteen": "15",
    "sixteen": "16", "seventeen": "17", "eighteen": "18", "nineteen": "19", "twenty": "20",
    "thirty": "30", "forty": "40", "fifty": "50", "sixty": "60", "seventy": "70",
    "eighty": "80", "ninety": "90",
}
_UK_US_MAP = {
    "analysed": "analyzed", "analyse": "analyze", "behaviour": "behavior",
    "centres": "centers", "centre": "center", "colour": "color", "favour": "favor",
    "haemorrhage": "hemorrhage", "labelled": "labeled", "litre": "liter",
    "metres": "meters", "metre": "meter", "modelling": "modeling", "modelled": "modeled",
    "oedema": "edema", "organisation": "organization", "randomised": "randomized",
    "randomise": "randomize", "signalling": "signaling", "signalled": "signaled",
    "trialled": "trialed", "tumour": "tumor",
}


def _canonicalize_for_diff(raw: str) -> list[str]:
    """Normalize text into comparable lowercase words, smoothing UK/US spelling and simple numeric forms."""
    text = raw.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    text = text.replace("%", " percent ").replace("=", " equals ").replace("<", " less than ").replace(">", " greater than ")
    text = text.replace("cm²", " square centimeters ")
    text = re.sub(r"[\u2014\u2013/\-]", " ", text.lower())
    out: list[str] = []
    for tok in re.findall(r"[a-z0-9]+(?:\.[0-9]+)?(?:'[a-z]+)?", text):
        if re.fullmatch(r"\d+\.0+", tok):
            tok = tok.split(".", 1)[0]
        tok = _NUMBER_WORD_MAP.get(tok, tok)
        tok = _UK_US_MAP.get(tok, tok)
        if len(tok) > 5 and tok.endswith(("ised", "ising", "isation")):
            tok = tok.replace("ised", "ized").replace("ising", "izing").replace("isation", "ization")
        out.append(tok)
    return out


def _is_content_span(tokens: list[str]) -> bool:
    return any((any(ch.isdigit() for ch in t) or (len(t) >= 3 and t not in _SANITY_STOPWORDS)) for t in tokens)


def check_transcript_fidelity(
    expected_text: str,
    aligned_words: list[dict[str, Any]],
    scene_id: str,
    applied_pairs: list[tuple[str, str]] | None = None,
) -> list[dict[str, Any]]:
    """Compare canonical scene narration vs. Whisper transcript and return suspicious content-word diffs."""
    exp_tokens = _canonicalize_for_diff(expected_text)
    got_tokens: list[str] = []
    got_frames: list[int] = []
    for entry in aligned_words:
        sub = _canonicalize_for_diff(str(entry.get("word", "")))
        frame = int(entry.get("start_frame", 0))
        for tok in sub:
            got_tokens.append(tok)
            got_frames.append(frame)

    # Allow phonetic target strings from pronunciation_map when Whisper kept the respelled output
    pron_equivalents: set[tuple[tuple[str, ...], tuple[str, ...]]] = set()
    for canonical, spoken in applied_pairs or []:
        c_toks = tuple(_canonicalize_for_diff(canonical))
        s_toks = tuple(_canonicalize_for_diff(spoken))
        if c_toks and s_toks:
            pron_equivalents.add((c_toks, s_toks))

    matcher = difflib.SequenceMatcher(None, exp_tokens, got_tokens, autojunk=False)
    issues: list[dict[str, Any]] = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            continue
        exp_span = exp_tokens[i1:i2]
        got_span = got_tokens[j1:j2]
        if (tuple(exp_span), tuple(got_span)) in pron_equivalents:
            continue
        if "".join(exp_span) == "".join(got_span):
            continue
        if not (_is_content_span(exp_span) or _is_content_span(got_span)):
            continue
        approx_frame = got_frames[min(j1, len(got_frames) - 1)] if got_frames else 0
        issues.append(
            {
                "scene_id": scene_id,
                "kind": tag,
                "expected": " ".join(exp_span) if exp_span else "<none>",
                "heard": " ".join(got_span) if got_span else "<omitted>",
                "frame": approx_frame,
            }
        )
    return issues


def load_pronunciation_map(
    default_path: Path | None = DEFAULT_PRONUNCIATION_PATH,
    overrides: dict[str, str] | None = None,
) -> dict[str, str]:
    """Load default scientific pronunciation JSON and merge storyboard overrides on top."""
    merged: dict[str, str] = {}
    if default_path and default_path.expanduser().is_file():
        data = json.loads(default_path.expanduser().read_text(encoding="utf-8"))
        if isinstance(data, dict):
            merged.update({str(k): str(v) for k, v in data.items() if str(k).strip()})
    if overrides:
        merged.update({str(k): str(v) for k, v in overrides.items() if str(k).strip()})
    return merged


def apply_pronunciation_map(text: str, pron_map: dict[str, str]) -> tuple[str, list[tuple[str, str]]]:
    """Rewrite TTS text using pronunciation entries longest-first; return (tts_text, applied_pairs)."""
    if not pron_map:
        return text, []
    out = text
    applied: list[tuple[str, str]] = []
    for key in sorted(pron_map.keys(), key=len, reverse=True):
        replacement = pron_map[key].strip()
        if not key or not replacement:
            continue
        escaped = re.escape(key)
        prefix = r"(?<![A-Za-z0-9_])" if key[0].isalnum() else ""
        suffix = r"(?![A-Za-z0-9_])" if key[-1].isalnum() else ""
        has_upper = any(ch.isupper() for ch in key)
        flags = 0 if has_upper else re.IGNORECASE
        pattern = re.compile(f"{prefix}{escaped}{suffix}", flags)
        if pattern.search(out):
            out = pattern.sub(lambda _m, rep=f" {replacement} ": rep, out)
            applied.append((key, replacement))
    out = re.sub(r"\s+([,.;:!?])", r"\1", out)
    out = re.sub(r"\s{2,}", " ", out).strip()
    return out, applied


def _norm_token(tok: str) -> str:
    _, core, _ = OUTER_PUNCT_RE.match(tok).groups()  # type: ignore[union-attr]
    return re.sub(r"[^a-z0-9%+.µμ<>-]", "", core.lower())


def _restore_canonical_spelling(
    words: list[dict[str, Any]],
    applied_pairs: list[tuple[str, str]],
) -> list[dict[str, Any]]:
    """Map Whisper-recognized phonetic expansions (including hyphen-joined forms like 'state-of-the-art')
    back to canonical scientific spelling without shifting audio sync."""
    if not words or not applied_pairs:
        return words

    def split_subtokens(raw: str) -> list[str]:
        parts = [_norm_token(p).replace("-", "") for p in re.split(r"[\s\-–—]+", raw.strip())]
        return [p for p in parts if p]

    phrase_rules: list[tuple[list[str], str]] = []
    for canonical, spoken in applied_pairs:
        spoken_tokens = split_subtokens(spoken)
        if spoken_tokens:
            phrase_rules.append((spoken_tokens, canonical))
    phrase_rules.sort(key=lambda item: len(item[0]), reverse=True)

    word_subs = [split_subtokens(w["word"]) for w in words]

    restored: list[dict[str, Any]] = []
    i = 0
    n = len(words)
    while i < n:
        matched = False
        if word_subs[i]:
            for spoken_seq, canonical in phrase_rules:
                target_len = len(spoken_seq)
                collected: list[str] = []
                j = i
                while j < n and len(collected) < target_len:
                    collected.extend(word_subs[j])
                    j += 1
                if collected == spoken_seq:
                    lead = OUTER_PUNCT_RE.match(words[i]["word"]).group(1)  # type: ignore[union-attr]
                    trail = OUTER_PUNCT_RE.match(words[j - 1]["word"]).group(3)  # type: ignore[union-attr]
                    if canonical.endswith((".", "!", "?", "<", ">", "=")) and trail == canonical[-1]:
                        trail = ""
                    merged = dict(words[i])
                    merged["word"] = f"{lead}{canonical}{trail}"
                    merged["end_sec"] = words[j - 1]["end_sec"]
                    merged["end_frame"] = words[j - 1]["end_frame"]
                    restored.append(merged)
                    i = j
                    matched = True
                    break
        if not matched:
            restored.append(words[i])
            i += 1
    return restored


def synthesize_text(
    kokoro: Kokoro,
    text: str,
    voice_spec: str,
    speed: float = 1.0,
    lang: str | None = None,
    target_sr: int = DEFAULT_SAMPLE_RATE,
    pron_map: dict[str, str] | None = None,
) -> tuple[np.ndarray, str, str, list[tuple[str, str]]]:
    """Direct single-utterance Kokoro synthesis helper (used by audition_voices.py)."""
    resolved_lang = infer_lang_for_voice(voice_spec, lang)
    voice_style = resolve_voice_style(kokoro, voice_spec)
    tts_text, applied_pairs = apply_pronunciation_map(text, pron_map or {})
    chunks = chunk_text_for_backend(tts_text, backend="kokoro")
    rendered: list[np.ndarray] = []
    gap = np.zeros(int(round(0.11 * target_sr)), dtype=np.float32)
    for idx, chunk in enumerate(chunks):
        samples, sr = kokoro.create(chunk, voice=voice_style, speed=speed, lang=resolved_lang)
        samples = resample_audio(np.asarray(samples, dtype=np.float32), int(sr), target_sr)
        samples = trim_edge_silence(samples, target_sr)
        rendered.append(samples)
        if idx < len(chunks) - 1:
            rendered.append(gap)
    merged = np.concatenate(rendered) if rendered else np.zeros(target_sr, dtype=np.float32)
    return normalize_scene_rms(merged), resolved_lang, tts_text, applied_pairs


def master_loudnorm(
    wav_path: Path,
    sample_rate: int = DEFAULT_SAMPLE_RATE,
    target_lufs: float = DEFAULT_TARGET_LUFS,
    target_tp: float = DEFAULT_TARGET_TP,
    target_lra: float = DEFAULT_TARGET_LRA,
    expected_samples: int | None = None,
) -> dict[str, Any]:
    """Apply two-pass FFmpeg EBU R128 loudness normalization in place, targeting -16 LUFS / -1.5 dBTP."""
    ffmpeg = find_ffmpeg()
    wav_path = wav_path.expanduser().resolve()

    pass1_filter = f"loudnorm=I={target_lufs}:TP={target_tp}:LRA={target_lra}:print_format=json"
    p1 = subprocess.run(
        [ffmpeg, "-hide_banner", "-y", "-i", str(wav_path), "-af", pass1_filter, "-f", "null", "-"],
        capture_output=True,
        text=True,
        check=True,
    )
    match = LOUDNORM_JSON_RE.search(p1.stderr)
    if not match:
        raise RuntimeError(f"Failed to parse FFmpeg loudnorm stats:\n{p1.stderr[-800:]}")
    measured = json.loads(match.group(0))

    use_linear = all(
        measured.get(k) not in (None, "-inf", "inf", "nan")
        for k in ("input_i", "input_tp", "input_lra", "input_thresh", "target_offset")
    )
    if use_linear:
        pass2_filter = (
            f"loudnorm=I={target_lufs}:TP={target_tp}:LRA={target_lra}:"
            f"measured_I={measured['input_i']}:measured_TP={measured['input_tp']}:"
            f"measured_LRA={measured['input_lra']}:measured_thresh={measured['input_thresh']}:"
            f"offset={measured['target_offset']}:linear=true:print_format=json"
        )
    else:
        pass2_filter = f"loudnorm=I={target_lufs}:TP={target_tp}:LRA={target_lra}:print_format=json"

    with tempfile.NamedTemporaryFile(dir=str(wav_path.parent), suffix=".wav", delete=False) as tmp:
        tmp_path = Path(tmp.name)

    try:
        p2 = subprocess.run(
            [
                ffmpeg,
                "-hide_banner",
                "-y",
                "-i",
                str(wav_path),
                "-af",
                pass2_filter,
                "-ar",
                str(sample_rate),
                "-ac",
                "1",
                "-c:a",
                "pcm_s16le",
                str(tmp_path),
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        if expected_samples is not None:
            data, sr = sf.read(str(tmp_path), dtype="float32")
            if data.shape[0] > expected_samples:
                data = data[:expected_samples]
            elif data.shape[0] < expected_samples:
                data = np.pad(data, (0, expected_samples - data.shape[0]))
            sf.write(str(wav_path), data, sr, subtype="PCM_16")
            tmp_path.unlink(missing_ok=True)
        else:
            tmp_path.replace(wav_path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise

    out_match = LOUDNORM_JSON_RE.search(p2.stderr)
    out_stats = json.loads(out_match.group(0)) if out_match else {}
    return {
        "target_lufs": target_lufs,
        "target_tp_db": target_tp,
        "input_lufs": float(measured.get("input_i", 0.0)),
        "output_lufs": float(out_stats.get("output_i", target_lufs)),
        "output_tp_db": float(out_stats.get("output_tp", target_tp)),
        "output_lra": float(out_stats.get("output_lra", 0.0)),
        "linear": bool(use_linear),
    }


def mix_bgm(
    narration_wav: Path,
    bgm_path: Path,
    out_wav: Path,
    duck_db: float = DEFAULT_BGM_DUCK_DB,
    fade_in_sec: float = 1.2,
    fade_out_sec: float = 2.0,
    target_lufs: float = DEFAULT_TARGET_LUFS,
) -> Path:
    """Loop/trim a BGM track, normalize and duck it to `duck_db` under narration with smooth fades."""
    ffmpeg = find_ffmpeg()
    narration_wav = narration_wav.expanduser().resolve()
    bgm_path = bgm_path.expanduser().resolve()
    out_wav = out_wav.expanduser().resolve()
    if not bgm_path.is_file():
        raise FileNotFoundError(f"BGM track not found: {bgm_path}")

    info = sf.info(str(narration_wav))
    dur = max(0.2, float(info.duration))
    fade_in = min(fade_in_sec, dur * 0.25)
    fade_out = min(fade_out_sec, dur * 0.35)
    fade_out_start = max(0.0, dur - fade_out)

    filter_complex = (
        f"[0:a]aformat=sample_rates=48000:channel_layouts=mono,"
        f"pan=stereo|c0=0.707107*c0|c1=0.707107*c0[vox];"
        f"[1:a]aformat=sample_rates=48000:channel_layouts=stereo,"
        f"atrim=0:{dur:.4f},asetpts=N/SR/TB,"
        f"loudnorm=I={target_lufs}:TP={DEFAULT_TARGET_TP}:LRA=11,"
        f"volume={duck_db}dB,"
        f"afade=t=in:st=0:d={fade_in:.3f},"
        f"afade=t=out:st={fade_out_start:.3f}:d={fade_out:.3f}[bed];"
        f"[vox][bed]amix=inputs=2:duration=first:dropout_transition=0:normalize=0,"
        f"alimiter=limit=0.891:level=0[out]"
    )
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            ffmpeg,
            "-hide_banner",
            "-y",
            "-i",
            str(narration_wav),
            "-stream_loop",
            "-1",
            "-i",
            str(bgm_path),
            "-filter_complex",
            filter_complex,
            "-map",
            "[out]",
            "-ar",
            "48000",
            "-ac",
            "2",
            "-c:a",
            "pcm_s16le",
            str(out_wav),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    return out_wav


def _resolve_whisper_device(requested: str) -> tuple[str, str]:
    if requested == "cpu":
        return "cpu", "int8"
    if requested == "cuda":
        return "cuda", "float16"
    try:
        import ctranslate2

        if ctranslate2.get_cuda_device_count() > 0:
            ctypes.CDLL("libcudnn_ops.so.9")
            return "cuda", "float16"
    except Exception:
        pass
    return "cpu", "int8"


def _align_scene_words(
    whisper: WhisperModel,
    samples: np.ndarray,
    sample_rate: int,
    prompt_text: str,
    applied_pairs: list[tuple[str, str]],
    offset_sec: float,
    scene_duration_sec: float,
    fps: int,
    scene_id: str,
) -> list[dict[str, Any]]:
    audio_16k = resample_audio(samples, sample_rate, 16000)
    segments, _info = whisper.transcribe(
        audio_16k,
        language="en",
        word_timestamps=True,
        vad_filter=False,
        beam_size=5,
        initial_prompt=prompt_text,
        condition_on_previous_text=True,
    )
    words: list[dict[str, Any]] = []
    prev_end = offset_sec
    max_end = offset_sec + scene_duration_sec

    for seg in segments:
        for w in seg.words or []:
            token = w.word.strip()
            if not token:
                continue
            start_s = max(prev_end, offset_sec + float(w.start))
            end_s = min(max_end, max(start_s + 0.04, offset_sec + float(w.end)))
            if start_s >= max_end:
                start_s = max(offset_sec, max_end - 0.05)
                end_s = max_end
            start_frame = int(round(start_s * fps))
            end_frame = max(start_frame + 1, int(round(end_s * fps)))
            if words and (
                token.startswith(("-", "'", "’", "%", ",", ".", "!", "?", ";", ":"))
                or words[-1]["word"].endswith("-")
            ):
                words[-1]["word"] = f"{words[-1]['word']}{token}"
                words[-1]["end_sec"] = round(max(words[-1]["end_sec"], end_s), 4)
                words[-1]["end_frame"] = max(words[-1]["end_frame"], end_frame)
            else:
                words.append(
                    {
                        "word": token,
                        "scene_id": scene_id,
                        "start_sec": round(start_s, 4),
                        "end_sec": round(end_s, 4),
                        "start_frame": start_frame,
                        "end_frame": end_frame,
                        "probability": round(float(getattr(w, "probability", 1.0)), 4),
                    }
                )
            prev_end = start_s

    if not words:
        tokens = prompt_text.split()
        step = scene_duration_sec / max(1, len(tokens))
        for i, token in enumerate(tokens):
            start_s = offset_sec + i * step
            end_s = offset_sec + (i + 1) * step
            start_frame = int(round(start_s * fps))
            end_frame = max(start_frame + 1, int(round(end_s * fps)))
            words.append(
                {
                    "word": token,
                    "scene_id": scene_id,
                    "start_sec": round(start_s, 4),
                    "end_sec": round(end_s, 4),
                    "start_frame": start_frame,
                    "end_frame": end_frame,
                    "probability": 0.0,
                }
            )
    return _restore_canonical_spelling(words, applied_pairs)


def generate_audio_and_timing(
    storyboard_path: Path,
    output_dir: Path,
    model_dir: Path = DEFAULT_MODEL_DIR,
    pronunciation_path: Path | None = DEFAULT_PRONUNCIATION_PATH,
    tts_backend: str | None = None,
    tts_python: Path | str | None = None,
    tts_device: str = "auto",
    voice: str | None = None,
    voice_ref: str | None = None,
    exaggeration: float | None = None,
    cfg_weight: float | None = None,
    speed: float | None = None,
    lang: str | None = None,
    seed: int = 42,
    pause_sec: float = DEFAULT_PAUSE_SEC,
    lead_sec: float = DEFAULT_LEAD_SEC,
    tail_sec: float = DEFAULT_TAIL_SEC,
    fps: int = DEFAULT_FPS,
    sample_rate: int = DEFAULT_SAMPLE_RATE,
    target_lufs: float = DEFAULT_TARGET_LUFS,
    whisper_model_name: str = DEFAULT_WHISPER_MODEL,
    device: str = "auto",
) -> Path:
    """Synthesize per-scene audio using the configured TTS backend(s), master to -16 LUFS, and align words."""
    storyboard_path = storyboard_path.expanduser().resolve()
    sb = load_storyboard(storyboard_path)
    default_backend = (tts_backend or sb.tts_backend).strip().lower()
    default_voice = voice or sb.voice
    default_voice_ref = voice_ref if voice_ref is not None else sb.voice_ref
    default_exag = (
        exaggeration
        if exaggeration is not None
        else (sb.exaggeration if sb.exaggeration is not None else DEFAULT_CHATTERBOX_EXAGGERATION)
    )
    default_cfg = (
        cfg_weight
        if cfg_weight is not None
        else (sb.cfg_weight if sb.cfg_weight is not None else DEFAULT_CHATTERBOX_CFG_WEIGHT)
    )
    default_speed = speed if speed is not None else sb.speed
    default_lang = lang if lang is not None else sb.lang
    merged_pron = load_pronunciation_map(pronunciation_path, sb.pronunciation_map)

    output_dir = output_dir.expanduser().resolve()
    audio_dir = output_dir / "audio"
    scenes_audio_dir = audio_dir / "scenes"
    scenes_audio_dir.mkdir(parents=True, exist_ok=True)
    search_roots = [output_dir, storyboard_path.parent, PROJECT_ROOT, DATA_DIR, DEFAULT_VOICES_DIR]

    t0 = time.perf_counter()
    requests_by_backend: dict[str, list[SceneSynthesisRequest]] = defaultdict(list)
    scene_meta: list[dict[str, Any]] = []

    for idx, scene in enumerate(sb.scenes):
        sc_backend = (scene.tts_backend or default_backend).strip().lower()
        sc_voice = scene.voice or default_voice
        sc_voice_ref = scene.voice_ref if scene.voice_ref is not None else default_voice_ref
        sc_exag = scene.exaggeration if scene.exaggeration is not None else default_exag
        sc_cfg = scene.cfg_weight if scene.cfg_weight is not None else default_cfg
        sc_speed = scene.speed if scene.speed is not None else default_speed
        sc_lang_override = scene.lang if scene.lang is not None else (default_lang if scene.voice is None else None)
        tts_text, applied_pairs = apply_pronunciation_map(scene.narration, merged_pron)
        req = SceneSynthesisRequest(
            index=idx,
            scene_id=scene.id,
            backend=sc_backend,
            tts_text=tts_text,
            voice=sc_voice,
            speed=sc_speed,
            lang=sc_lang_override,
            voice_ref=sc_voice_ref,
            exaggeration=sc_exag if sc_backend == "chatterbox" else None,
            cfg_weight=sc_cfg if sc_backend in ("chatterbox", "f5") else None,
            seed=seed + idx * 100,
        )
        requests_by_backend[sc_backend].append(req)
        scene_meta.append({"scene": scene, "req": req, "applied_pairs": applied_pairs})

    print(
        f"[generate_audio] Synthesizing {len(sb.scenes)} scene(s) "
        f"(default_backend={default_backend}, backends={sorted(requests_by_backend.keys())}, "
        f"pron_terms={len(merged_pron)})..."
    )

    waveforms: dict[int, np.ndarray] = {}
    resolved_langs: dict[int, str] = {}
    backend_telemetry: dict[str, Any] = {}
    for backend_name, backend_reqs in requests_by_backend.items():
        backend = create_tts_backend(
            backend_name=backend_name,
            model_dir=model_dir,
            tts_python=tts_python,
            tts_device=tts_device,
            search_roots=search_roots,
        )
        batch_out = backend.synthesize_batch(backend_reqs, target_sr=sample_rate)
        waveforms.update(batch_out.waveforms)
        resolved_langs.update(batch_out.resolved_langs)
        backend_telemetry[backend_name] = batch_out.metadata

    scene_records: list[dict[str, Any]] = []
    for item in scene_meta:
        scene = item["scene"]
        req = item["req"]
        samples = waveforms[req.index]
        sc_lang = resolved_langs[req.index]
        scene_wav = scenes_audio_dir / f"{req.index:02d}_{scene.id}.wav"
        sf.write(str(scene_wav), samples, sample_rate, subtype="PCM_16")
        dur_s = samples.size / float(sample_rate)
        n_words = max(1, len(scene.narration.split()))
        wpm = (n_words / max(0.05, dur_s)) * 60.0
        note = f", rewrites={len(item['applied_pairs'])}" if item["applied_pairs"] else ""
        if req.backend == "kokoro":
            detail = f"kokoro:{req.voice}/{sc_lang} @ {req.speed}x"
        else:
            ref_tag = Path(req.voice_ref).name if req.voice_ref else "builtin"
            detail = f"{req.backend}:{ref_tag} exag={req.exaggeration} cfg={req.cfg_weight}"
            if abs(req.speed - 1.0) > 0.01:
                detail += f" @ {req.speed}x"
        print(f"  - scene {req.index:02d} ({scene.id}): {dur_s:.2f}s (~{wpm:.0f} WPM) [{detail}{note}]")
        scene_records.append(
            {
                "scene": scene,
                "req": req,
                "wav": scene_wav,
                "samples": samples,
                "lang": sc_lang,
                "applied_pairs": item["applied_pairs"],
            }
        )

    lead_samples = int(round(lead_sec * sample_rate))
    pause_samples = int(round(pause_sec * sample_rate))
    tail_samples = int(round(tail_sec * sample_rate))

    timeline_parts: list[np.ndarray] = []
    if lead_samples > 0:
        timeline_parts.append(np.zeros(lead_samples, dtype=np.float32))

    speech_spans: list[tuple[float, float]] = []
    cursor_samples = lead_samples
    for idx, rec in enumerate(scene_records):
        samples = rec["samples"]
        start_sec = cursor_samples / float(sample_rate)
        timeline_parts.append(samples)
        cursor_samples += samples.size
        end_sec = cursor_samples / float(sample_rate)
        speech_spans.append((start_sec, end_sec))
        if idx < len(scene_records) - 1 and pause_samples > 0:
            timeline_parts.append(np.zeros(pause_samples, dtype=np.float32))
            cursor_samples += pause_samples

    if tail_samples > 0:
        timeline_parts.append(np.zeros(tail_samples, dtype=np.float32))
        cursor_samples += tail_samples

    full_audio = np.concatenate(timeline_parts)
    narration_wav = audio_dir / "narration.wav"
    sf.write(str(narration_wav), full_audio, sample_rate, subtype="PCM_16")
    loudnorm_stats = master_loudnorm(
        narration_wav,
        sample_rate=sample_rate,
        target_lufs=target_lufs,
        expected_samples=int(full_audio.size),
    )
    total_duration_sec = cursor_samples / float(sample_rate)
    total_frames = int(np.ceil(total_duration_sec * fps))
    tts_elapsed = time.perf_counter() - t0
    print(
        f"[generate_audio] Mastered {narration_wav} ({total_duration_sec:.2f}s, {total_frames} frames, "
        f"{loudnorm_stats['input_lufs']:.1f} -> {loudnorm_stats['output_lufs']:.1f} LUFS, "
        f"TP={loudnorm_stats['output_tp_db']:.1f} dBTP) in {tts_elapsed:.2f}s"
    )

    t1 = time.perf_counter()
    resolved_device, compute_type = _resolve_whisper_device(device)
    print(f"[generate_audio] Aligning words with faster-whisper '{whisper_model_name}' ({resolved_device}/{compute_type})...")
    whisper = WhisperModel(whisper_model_name, device=resolved_device, compute_type=compute_type)

    scenes_timing: list[dict[str, Any]] = []
    all_words: list[dict[str, Any]] = []
    num_scenes = len(scene_records)

    for idx, rec in enumerate(scene_records):
        scene = rec["scene"]
        req = rec["req"]
        samples = rec["samples"]
        speech_start, speech_end = speech_spans[idx]
        if idx == 0:
            seg_start = 0.0
            start_frame = 0
        else:
            seg_start = speech_spans[idx - 1][1] + pause_sec * 0.5
            start_frame = scenes_timing[-1]["end_frame"]

        if idx == num_scenes - 1:
            seg_end = total_duration_sec
            end_frame = total_frames
        else:
            seg_end = speech_end + pause_sec * 0.5
            end_frame = max(start_frame + 1, int(round(seg_end * fps)))

        words = _align_scene_words(
            whisper=whisper,
            samples=samples,
            sample_rate=sample_rate,
            prompt_text=scene.narration,
            applied_pairs=rec["applied_pairs"],
            offset_sec=speech_start,
            scene_duration_sec=samples.size / float(sample_rate),
            fps=fps,
            scene_id=scene.id,
        )
        all_words.extend(words)
        transcript_warnings = check_transcript_fidelity(
            expected_text=scene.narration,
            aligned_words=words,
            scene_id=scene.id,
            applied_pairs=rec["applied_pairs"],
        )
        if transcript_warnings:
            summary = "; ".join(
                f"'{w['expected']}' -> '{w['heard']}' (@f{w['frame']})" for w in transcript_warnings[:8]
            )
            extra = f" (+{len(transcript_warnings) - 8} more)" if len(transcript_warnings) > 8 else ""
            print(
                f"[generate_audio] WARNING transcript diff in scene '{scene.id}' [{req.backend}]: {summary}{extra}",
                file=sys.stderr,
            )
        scenes_timing.append(
            {
                "id": scene.id,
                "index": idx,
                "template": scene.template,
                "tts_backend": req.backend,
                "voice": req.voice if req.backend == "kokoro" else (req.voice_ref or f"{req.backend}_builtin"),
                "voice_ref": req.voice_ref,
                "exaggeration": req.exaggeration,
                "cfg_weight": req.cfg_weight,
                "lang": rec["lang"],
                "speed": req.speed,
                "audio_file": str(rec["wav"].relative_to(output_dir)),
                "tts_text": req.tts_text,
                "start_sec": round(seg_start, 4),
                "end_sec": round(seg_end, 4),
                "speech_start_sec": round(speech_start, 4),
                "speech_end_sec": round(speech_end, 4),
                "duration_sec": round(seg_end - seg_start, 4),
                "start_frame": start_frame,
                "end_frame": end_frame,
                "duration_frames": end_frame - start_frame,
                "word_count": len(words),
                "transcript_warnings": transcript_warnings,
                "words": words,
            }
        )

    whisper_elapsed = time.perf_counter() - t1
    resolved_default_lang = (
        infer_lang_for_voice(default_voice, default_lang) if default_backend == "kokoro" else (default_lang or "en")
    )
    timing_payload = {
        "fps": fps,
        "sample_rate": sample_rate,
        "tts_backend": default_backend,
        "tts_backends_used": backend_telemetry,
        "voice": default_voice if default_backend == "kokoro" else (default_voice_ref or f"{default_backend}_builtin"),
        "voice_ref": default_voice_ref,
        "exaggeration": default_exag if default_backend == "chatterbox" else None,
        "cfg_weight": default_cfg if default_backend in ("chatterbox", "f5") else None,
        "speed": default_speed,
        "lang": resolved_default_lang,
        "pause_sec": pause_sec,
        "lead_sec": lead_sec,
        "tail_sec": tail_sec,
        "total_duration_sec": round(total_duration_sec, 4),
        "total_frames": total_frames,
        "audio_file": str(narration_wav.relative_to(output_dir)),
        "loudnorm": loudnorm_stats,
        "whisper_model": whisper_model_name,
        "whisper_device": f"{resolved_device}/{compute_type}",
        "tts_elapsed_sec": round(tts_elapsed, 2),
        "alignment_elapsed_sec": round(whisper_elapsed, 2),
        "scenes": scenes_timing,
        "words": all_words,
    }
    timing_path = output_dir / "timing.json"
    timing_path.write_text(json.dumps(timing_payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"[generate_audio] Wrote {timing_path} ({len(all_words)} aligned words) in {whisper_elapsed:.2f}s")
    return timing_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate mastered TTS narration and Whisper word timestamps.")
    parser.add_argument("--storyboard", required=True, type=Path, help="Path to storyboard.json.")
    parser.add_argument("--output-dir", required=True, type=Path, help="Paper results directory (e.g. 04_results/<paper_id>).")
    parser.add_argument(
        "--tts-backend",
        default=None,
        choices=["kokoro", "chatterbox", "f5"],
        help="TTS backend override (default: storyboard setting, usually 'kokoro').",
    )
    parser.add_argument(
        "--tts-python",
        default=None,
        type=Path,
        help="Path to the isolated paper2vid-tts Python interpreter (auto-discovered if omitted).",
    )
    parser.add_argument("--tts-device", default="auto", choices=["auto", "cuda", "cpu"], help="GPU TTS worker device.")
    parser.add_argument("--model-dir", default=DEFAULT_MODEL_DIR, type=Path, help="Directory with Kokoro ONNX files.")
    parser.add_argument(
        "--pronunciation",
        default=DEFAULT_PRONUNCIATION_PATH,
        type=Path,
        help="Base scientific pronunciation JSON (default: 01_data/pronunciation.json).",
    )
    parser.add_argument(
        "--voice",
        default=None,
        help=f"Kokoro voice ID or weighted blend (default: '{DEFAULT_VOICE}', auto en-us).",
    )
    parser.add_argument("--voice-ref", default=None, help="Optional 10-15s reference WAV for zero-shot GPU cloning.")
    parser.add_argument(
        "--exaggeration",
        default=None,
        type=float,
        help=f"Chatterbox expressiveness weight (default: {DEFAULT_CHATTERBOX_EXAGGERATION:.2f}).",
    )
    parser.add_argument(
        "--cfg-weight",
        default=None,
        type=float,
        help=f"Chatterbox/F5 CFG pacing weight (default: {DEFAULT_CHATTERBOX_CFG_WEIGHT:.2f}).",
    )
    parser.add_argument("--speed", default=None, type=float, help="Override speech speed multiplier.")
    parser.add_argument("--lang", default=None, help="Override Kokoro language code (auto en-gb/en-us by default).")
    parser.add_argument("--seed", default=42, type=int, help="Base deterministic seed for GPU neural TTS.")
    parser.add_argument("--pause-sec", default=DEFAULT_PAUSE_SEC, type=float, help="Silence pause between scenes (sec).")
    parser.add_argument("--lead-sec", default=DEFAULT_LEAD_SEC, type=float, help="Leading silence before first scene (sec).")
    parser.add_argument("--tail-sec", default=DEFAULT_TAIL_SEC, type=float, help="Trailing silence after last scene (sec).")
    parser.add_argument("--fps", default=DEFAULT_FPS, type=int, help="Target video frame rate (default: 30).")
    parser.add_argument("--target-lufs", default=DEFAULT_TARGET_LUFS, type=float, help="Loudnorm target integrated LUFS.")
    parser.add_argument("--whisper-model", default=DEFAULT_WHISPER_MODEL, help="faster-whisper model name.")
    parser.add_argument("--device", default="auto", choices=["auto", "cpu", "cuda"], help="Whisper compute device.")
    args = parser.parse_args()

    generate_audio_and_timing(
        storyboard_path=args.storyboard,
        output_dir=args.output_dir,
        model_dir=args.model_dir,
        pronunciation_path=args.pronunciation,
        tts_backend=args.tts_backend,
        tts_python=args.tts_python,
        tts_device=args.tts_device,
        voice=args.voice,
        voice_ref=args.voice_ref,
        exaggeration=args.exaggeration,
        cfg_weight=args.cfg_weight,
        speed=args.speed,
        lang=args.lang,
        seed=args.seed,
        pause_sec=args.pause_sec,
        lead_sec=args.lead_sec,
        tail_sec=args.tail_sec,
        fps=args.fps,
        target_lufs=args.target_lufs,
        whisper_model_name=args.whisper_model,
        device=args.device,
    )


if __name__ == "__main__":
    main()
