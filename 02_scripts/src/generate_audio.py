#!/usr/bin/env python3
"""Stage 3: Synthesize Kokoro-82M narration (with voice blending, auto-lang, pronunciation overrides,
two-pass -16 LUFS loudnorm, optional ducked BGM mix) and align word timestamps via faster-whisper."""

from __future__ import annotations

import argparse
import ctypes
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

import numpy as np
import soundfile as sf
from faster_whisper import WhisperModel
from kokoro_onnx import Kokoro

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import (
    DEFAULT_BGM_DUCK_DB,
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
    DEFAULT_WHISPER_MODEL,
)
from src.storyboard_schema import load_storyboard

SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")
LOUDNORM_JSON_RE = re.compile(r"\{[^{}]*\"input_i\"[^{}]*\}", re.DOTALL)
OUTER_PUNCT_RE = re.compile(r"^([^A-Za-z0-9%+µμ<>]*)(.*?)([^A-Za-z0-9%µμ<>]*)$")


def find_ffmpeg() -> str:
    """Resolve ffmpeg preferring the active Python environment's bin directory."""
    py_bin = str(Path(sys.executable).resolve().parent)
    search_path = f"{py_bin}:{os.environ.get('PATH', '')}"
    exe = shutil.which("ffmpeg", path=search_path)
    if not exe:
        raise RuntimeError("Could not locate `ffmpeg` on PATH. Activate the `paper2vid` conda environment.")
    return exe


def parse_voice_spec(spec: str) -> list[tuple[str, float]]:
    """Parse 'voice_id' or weighted blend 'voice1:0.6,voice2:0.4' with normalized weights summing to 1."""
    raw = spec.strip()
    if not raw:
        raise ValueError("Voice specification cannot be empty.")
    entries: list[tuple[str, float]] = []
    for part in raw.split(","):
        item = part.strip()
        if not item:
            continue
        if ":" in item:
            name_str, weight_str = item.split(":", 1)
            name = name_str.strip()
            try:
                weight = float(weight_str.strip())
            except ValueError as exc:
                raise ValueError(f"Invalid voice weight in '{item}' (from '{spec}').") from exc
        else:
            name = item
            weight = 1.0
        if not name:
            raise ValueError(f"Missing voice name in '{spec}'.")
        if weight <= 0:
            raise ValueError(f"Voice weight must be positive for '{name}', got {weight}.")
        entries.append((name, weight))

    if not entries:
        raise ValueError(f"No valid voices parsed from '{spec}'.")
    total = sum(w for _, w in entries)
    return [(name, w / total) for name, w in entries]


def infer_lang_for_voice(spec: str, override: str | None = None) -> str:
    """Select en-gb for British primary voices (bf_/bm_) and en-us for American voices (af_/am_)."""
    if override:
        return override.strip().lower()
    entries = parse_voice_spec(spec)
    primary_name = max(entries, key=lambda item: item[1])[0].lower()
    if primary_name.startswith(("bf_", "bm_")):
        return "en-gb"
    if primary_name.startswith(("af_", "am_")):
        return "en-us"
    prefix_map = {
        "ef_": "es",
        "em_": "es",
        "ff_": "fr-fr",
        "hf_": "hi",
        "hm_": "hi",
        "if_": "it",
        "im_": "it",
        "jf_": "ja",
        "jm_": "ja",
        "pf_": "pt-br",
        "pm_": "pt-br",
        "zf_": "cmn",
        "zm_": "cmn",
    }
    for prefix, code in prefix_map.items():
        if primary_name.startswith(prefix):
            return code
    return "en-us"


def resolve_voice_style(kokoro: Kokoro, spec: str) -> str | np.ndarray:
    """Return a single validated voice ID or a magnitude-preserving normalized weighted style vector."""
    entries = parse_voice_spec(spec)
    available = set(kokoro.get_voices()) if hasattr(kokoro, "get_voices") else set()
    for name, _ in entries:
        if available and name not in available:
            sample = ", ".join(sorted(v for v in available if v.startswith(("af_", "am_", "bf_", "bm_")))[:16])
            raise ValueError(f"Unknown Kokoro voice '{name}'. Available English examples: {sample} ...")

    if len(entries) == 1:
        return entries[0][0]

    blended: np.ndarray | None = None
    target_norm: np.ndarray | None = None
    for name, weight in entries:
        style = np.asarray(kokoro.get_voice_style(name), dtype=np.float32)
        slice_norm = np.linalg.norm(style, axis=-1, keepdims=True)
        blended = (weight * style) if blended is None else (blended + weight * style)
        target_norm = (weight * slice_norm) if target_norm is None else (target_norm + weight * slice_norm)

    assert blended is not None and target_norm is not None
    cur_norm = np.linalg.norm(blended, axis=-1, keepdims=True)
    scale = np.where(cur_norm > 1e-8, target_norm / np.maximum(cur_norm, 1e-8), 1.0)
    return (blended * scale).astype(np.float32)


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

    # Flatten each word into hyphen-split subtokens referencing its source word index so multi-word
    # expansions match whether Whisper emits spaces ("state of the art") or hyphens ("state-of-the-art").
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


def _chunk_narration(text: str, max_chars: int = 340) -> list[str]:
    """Split long narration cleanly on sentence boundaries inside Kokoro's phoneme window."""
    cleaned = re.sub(r"\s+", " ", text).strip()
    if len(cleaned) <= max_chars:
        return [cleaned]
    sentences = SENTENCE_SPLIT_RE.split(cleaned)
    chunks: list[str] = []
    current = ""
    for sent in sentences:
        if not sent:
            continue
        if len(current) + len(sent) + 1 <= max_chars:
            current = f"{current} {sent}".strip()
        else:
            if current:
                chunks.append(current)
            if len(sent) <= max_chars:
                current = sent
            else:
                clauses = re.split(r"(?<=[,;:])\s+", sent)
                sub = ""
                for clause in clauses:
                    if len(sub) + len(clause) + 1 <= max_chars:
                        sub = f"{sub} {clause}".strip()
                    else:
                        if sub:
                            chunks.append(sub)
                        sub = clause
                current = sub
    if current:
        chunks.append(current)
    return chunks or [cleaned]


def _normalize_scene_rms(samples: np.ndarray, target_rms: float = 0.14, peak_limit: float = 0.92) -> np.ndarray:
    """Level inter-scene loudness prior to concatenation and final two-pass EBU R128 mastering."""
    arr = np.asarray(samples, dtype=np.float32)
    if arr.ndim > 1:
        arr = arr.mean(axis=1)
    if arr.size == 0:
        return arr
    rms = float(np.sqrt(np.mean(np.square(arr))))
    if rms > 1e-6:
        arr = arr * (target_rms / rms)
    peak = float(np.max(np.abs(arr)))
    if peak > peak_limit:
        arr = arr * (peak_limit / peak)
    return np.clip(arr, -1.0, 1.0)


def _trim_edge_silence(samples: np.ndarray, sr: int, threshold: float = 0.004, pad_sec: float = 0.04) -> np.ndarray:
    if samples.size == 0:
        return samples
    active = np.flatnonzero(np.abs(samples) > threshold)
    if active.size == 0:
        return samples
    pad = int(round(pad_sec * sr))
    start = max(0, int(active[0]) - pad)
    end = min(samples.size, int(active[-1]) + pad)
    return samples[start:end]


def resample_audio(samples: np.ndarray, src_sr: int, dst_sr: int) -> np.ndarray:
    """Band-limited FFT resampling for clean rate conversion (e.g. 24 kHz -> 16 kHz) without PyAV."""
    arr = np.asarray(samples, dtype=np.float32)
    if src_sr == dst_sr or arr.size == 0:
        return arr
    target_len = max(1, int(round(arr.size * (dst_sr / float(src_sr)))))
    spectrum = np.fft.rfft(arr)
    target_bins = target_len // 2 + 1
    out_spec = np.zeros(target_bins, dtype=spectrum.dtype)
    copy_bins = min(spectrum.size, target_bins)
    out_spec[:copy_bins] = spectrum[:copy_bins]
    resampled = np.fft.irfft(out_spec, n=target_len) * (target_len / float(arr.size))
    return resampled.astype(np.float32)


def synthesize_text(
    kokoro: Kokoro,
    text: str,
    voice_spec: str,
    speed: float = 1.0,
    lang: str | None = None,
    target_sr: int = DEFAULT_SAMPLE_RATE,
    pron_map: dict[str, str] | None = None,
) -> tuple[np.ndarray, str, str, list[tuple[str, str]]]:
    """Synthesize normalized mono float32 waveform for a text string using voice spec/blend + pronunciation map."""
    resolved_lang = infer_lang_for_voice(voice_spec, lang)
    voice_style = resolve_voice_style(kokoro, voice_spec)
    tts_text, applied_pairs = apply_pronunciation_map(text, pron_map or {})
    chunks = _chunk_narration(tts_text)
    rendered: list[np.ndarray] = []
    gap = np.zeros(int(round(0.11 * target_sr)), dtype=np.float32)
    for idx, chunk in enumerate(chunks):
        samples, sr = kokoro.create(chunk, voice=voice_style, speed=speed, lang=resolved_lang)
        samples = resample_audio(np.asarray(samples, dtype=np.float32), int(sr), target_sr)
        samples = _trim_edge_silence(samples, target_sr)
        rendered.append(samples)
        if idx < len(chunks) - 1:
            rendered.append(gap)
    merged = np.concatenate(rendered) if rendered else np.zeros(target_sr, dtype=np.float32)
    return _normalize_scene_rms(merged), resolved_lang, tts_text, applied_pairs


def master_loudnorm(
    wav_path: Path,
    sample_rate: int = DEFAULT_SAMPLE_RATE,
    target_lufs: float = DEFAULT_TARGET_LUFS,
    target_tp: float = DEFAULT_TARGET_TP,
    target_lra: float = DEFAULT_TARGET_LRA,
    expected_samples: int | None = None,
) -> dict[str, float]:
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

    # Normalize BGM loudness to match narration reference, then duck by duck_db (default -28 dB).
    # `pan=stereo` with 0.7071 (-3 dB) preserves mono integrated LUFS across stereo output channels.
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
            if words and (token.startswith(("-", "'", "’", "%", ",", ".", "!", "?", ";", ":")) or words[-1]["word"].endswith("-")):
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
    voice: str | None = None,
    speed: float | None = None,
    lang: str | None = None,
    pause_sec: float = DEFAULT_PAUSE_SEC,
    lead_sec: float = DEFAULT_LEAD_SEC,
    tail_sec: float = DEFAULT_TAIL_SEC,
    fps: int = DEFAULT_FPS,
    sample_rate: int = DEFAULT_SAMPLE_RATE,
    target_lufs: float = DEFAULT_TARGET_LUFS,
    whisper_model_name: str = DEFAULT_WHISPER_MODEL,
    device: str = "auto",
) -> Path:
    """Synthesize per-scene Kokoro audio, concatenate, master to -16 LUFS, and align word timestamps."""
    sb = load_storyboard(storyboard_path)
    default_voice = voice or sb.voice
    default_speed = speed if speed is not None else sb.speed
    default_lang = lang if lang is not None else sb.lang
    merged_pron = load_pronunciation_map(pronunciation_path, sb.pronunciation_map)

    model_dir = model_dir.expanduser().resolve()
    onnx_path = model_dir / "kokoro-v1.0.onnx"
    voices_path = model_dir / "voices-v1.0.bin"
    if not onnx_path.is_file() or not voices_path.is_file():
        raise FileNotFoundError(
            f"Kokoro v1.0 model files not found in {model_dir}. "
            "Expected kokoro-v1.0.onnx and voices-v1.0.bin."
        )

    output_dir = output_dir.expanduser().resolve()
    audio_dir = output_dir / "audio"
    scenes_audio_dir = audio_dir / "scenes"
    scenes_audio_dir.mkdir(parents=True, exist_ok=True)

    t0 = time.perf_counter()
    resolved_default_lang = infer_lang_for_voice(default_voice, default_lang)
    print(
        f"[generate_audio] Loading Kokoro-82M from {model_dir} "
        f"(voice={default_voice}, lang={resolved_default_lang}, speed={default_speed}, "
        f"pron_terms={len(merged_pron)})..."
    )
    kokoro = Kokoro(str(onnx_path), str(voices_path))

    scene_records: list[dict[str, Any]] = []
    for idx, scene in enumerate(sb.scenes):
        sc_voice = scene.voice or default_voice
        sc_speed = scene.speed if scene.speed is not None else default_speed
        sc_lang_override = scene.lang if scene.lang is not None else (default_lang if scene.voice is None else None)
        samples, sc_lang, tts_text, applied_pairs = synthesize_text(
            kokoro=kokoro,
            text=scene.narration,
            voice_spec=sc_voice,
            speed=sc_speed,
            lang=sc_lang_override,
            target_sr=sample_rate,
            pron_map=merged_pron,
        )
        scene_wav = scenes_audio_dir / f"{idx:02d}_{scene.id}.wav"
        sf.write(str(scene_wav), samples, sample_rate, subtype="PCM_16")
        scene_records.append(
            {
                "scene": scene,
                "wav": scene_wav,
                "samples": samples,
                "voice": sc_voice,
                "lang": sc_lang,
                "speed": sc_speed,
                "tts_text": tts_text,
                "applied_pairs": applied_pairs,
            }
        )
        note = f", rewrites={len(applied_pairs)}" if applied_pairs else ""
        print(f"  - scene {idx:02d} ({scene.id}): {samples.size / sample_rate:.2f}s [{sc_voice} / {sc_lang} @ {sc_speed}x{note}]")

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
        scenes_timing.append(
            {
                "id": scene.id,
                "index": idx,
                "template": scene.template,
                "voice": rec["voice"],
                "lang": rec["lang"],
                "speed": rec["speed"],
                "audio_file": str(rec["wav"].relative_to(output_dir)),
                "tts_text": rec["tts_text"],
                "start_sec": round(seg_start, 4),
                "end_sec": round(seg_end, 4),
                "speech_start_sec": round(speech_start, 4),
                "speech_end_sec": round(speech_end, 4),
                "duration_sec": round(seg_end - seg_start, 4),
                "start_frame": start_frame,
                "end_frame": end_frame,
                "duration_frames": end_frame - start_frame,
                "word_count": len(words),
                "words": words,
            }
        )

    whisper_elapsed = time.perf_counter() - t1
    timing_payload = {
        "fps": fps,
        "sample_rate": sample_rate,
        "voice": default_voice,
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
    parser = argparse.ArgumentParser(description="Generate mastered Kokoro TTS narration and Whisper word timestamps.")
    parser.add_argument("--storyboard", required=True, type=Path, help="Path to storyboard.json.")
    parser.add_argument("--output-dir", required=True, type=Path, help="Paper results directory (e.g. 04_results/<paper_id>).")
    parser.add_argument("--model-dir", default=DEFAULT_MODEL_DIR, type=Path, help="Directory with Kokoro ONNX files.")
    parser.add_argument(
        "--pronunciation",
        default=DEFAULT_PRONUNCIATION_PATH,
        type=Path,
        help="Base scientific pronunciation JSON (default: 01_data/pronunciation.json).",
    )
    parser.add_argument("--voice", default=None, help="Voice ID or weighted blend (e.g. 'am_fenrir:0.6,bm_george:0.4').")
    parser.add_argument("--speed", default=None, type=float, help="Override speech speed multiplier.")
    parser.add_argument("--lang", default=None, help="Override Kokoro language code (auto en-gb/en-us by default).")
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
        voice=args.voice,
        speed=args.speed,
        lang=args.lang,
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
