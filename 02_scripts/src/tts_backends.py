"""Pluggable TTS backend abstraction supporting in-process Kokoro ONNX and isolated GPU sidecar workers."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import soundfile as sf
from kokoro_onnx import Kokoro

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import (
    DATA_DIR,
    DEFAULT_CHATTERBOX_CFG_WEIGHT,
    DEFAULT_CHATTERBOX_EXAGGERATION,
    DEFAULT_MODEL_DIR,
    DEFAULT_SAMPLE_RATE,
    DEFAULT_TTS_ENV_NAME,
    DEFAULT_VOICES_DIR,
    PROJECT_ROOT,
)

SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")
CLAUSE_SPLIT_RE = re.compile(r"(?<=[,;:\u2014\u2013])\s+|\s+[\u2014\u2013]\s+")
WORKER_SCRIPT = Path(__file__).resolve().parent / "tts_gpu_worker.py"


@dataclass
class SceneSynthesisRequest:
    """Normalized synthesis parameters for a single storyboard scene (after pronunciation rewriting)."""

    index: int
    scene_id: str
    backend: str
    tts_text: str
    voice: str
    speed: float = 1.0
    lang: str | None = None
    voice_ref: str | None = None
    exaggeration: float | None = None
    cfg_weight: float | None = None
    seed: int = 42


@dataclass
class BatchSynthesisOutput:
    """Per-scene waveforms mapped by scene index plus optional backend runtime telemetry."""

    waveforms: dict[int, np.ndarray] = field(default_factory=dict)
    resolved_langs: dict[int, str] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)


def find_ffmpeg() -> str:
    """Resolve ffmpeg preferring the active Python environment's bin directory."""
    py_bin = str(Path(sys.executable).resolve().parent)
    search_path = f"{py_bin}:{os.environ.get('PATH', '')}"
    exe = shutil.which("ffmpeg", path=search_path)
    if not exe:
        raise RuntimeError("Could not locate `ffmpeg` on PATH. Activate the `paper2vid` conda environment.")
    return exe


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


def normalize_scene_rms(samples: np.ndarray, target_rms: float = 0.14, peak_limit: float = 0.92) -> np.ndarray:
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


def trim_edge_silence(samples: np.ndarray, sr: int, threshold: float = 0.004, pad_sec: float = 0.04) -> np.ndarray:
    if samples.size == 0:
        return samples
    active = np.flatnonzero(np.abs(samples) > threshold)
    if active.size == 0:
        return samples
    pad = int(round(pad_sec * sr))
    start = max(0, int(active[0]) - pad)
    end = min(samples.size, int(active[-1]) + pad)
    return samples[start:end]


def _apply_atempo(samples: np.ndarray, sr: int, speed: float) -> np.ndarray:
    """Pitch-preserving time stretch via FFmpeg `atempo` when explicit speed != 1.0 is requested on GPU TTS."""
    if abs(speed - 1.0) <= 0.01 or samples.size == 0:
        return samples
    ffmpeg = find_ffmpeg()
    factors: list[float] = []
    rem = float(speed)
    while rem > 2.0:
        factors.append(2.0)
        rem /= 2.0
    while rem < 0.5:
        factors.append(0.5)
        rem /= 0.5
    factors.append(rem)
    flt = ",".join(f"atempo={f:.5f}" for f in factors)

    with tempfile.TemporaryDirectory(prefix="paper2vid_tempo_") as tmpdir:
        in_wav = Path(tmpdir) / "in.wav"
        out_wav = Path(tmpdir) / "out.wav"
        sf.write(str(in_wav), samples, sr, subtype="PCM_16")
        subprocess.run(
            [ffmpeg, "-hide_banner", "-y", "-i", str(in_wav), "-af", flt, "-ar", str(sr), "-ac", "1", str(out_wav)],
            capture_output=True,
            text=True,
            check=True,
        )
        stretched, _ = sf.read(str(out_wav), dtype="float32")
    return np.asarray(stretched, dtype=np.float32)


def _split_long_sentence(sentence: str, max_chars: int) -> list[str]:
    clauses = [c.strip() for c in CLAUSE_SPLIT_RE.split(sentence) if c.strip()]
    out: list[str] = []
    sub = ""
    for clause in clauses:
        if len(sub) + len(clause) + 1 <= max_chars:
            sub = f"{sub} {clause}".strip()
        else:
            if sub:
                out.append(sub)
            sub = clause
    if sub:
        out.append(sub)
    return out or [sentence]


def chunk_text_for_backend(text: str, backend: str = "kokoro", max_chars: int | None = None) -> list[str]:
    """Split narration into prosody-stable sentence chunks sized for the active TTS engine."""
    cleaned = re.sub(r"\s+", " ", text).strip()
    if not cleaned:
        return []
    sentences = [s.strip() for s in SENTENCE_SPLIT_RE.split(cleaned) if s.strip()]

    if backend == "kokoro":
        limit = max_chars or 340
        if len(cleaned) <= limit:
            return [cleaned]
        chunks: list[str] = []
        current = ""
        for sent in sentences:
            if len(current) + len(sent) + 1 <= limit:
                current = f"{current} {sent}".strip()
            else:
                if current:
                    chunks.append(current)
                if len(sent) <= limit:
                    current = sent
                else:
                    parts = _split_long_sentence(sent, limit)
                    chunks.extend(parts[:-1])
                    current = parts[-1]
        if current:
            chunks.append(current)
        return chunks or [cleaned]

    # Expressive GPU neural TTS (chatterbox / f5): keep individual sentences tight (~<=22 words)
    # for stable cadence, while pairing tiny 1-3 word lead-ins with a neighboring sentence so
    # autoregressive tokenizers do not stall on micro-utterances.
    limit = max_chars or 190
    raw_chunks: list[str] = []
    for sent in sentences:
        if len(sent) <= limit:
            raw_chunks.append(sent)
        else:
            raw_chunks.extend(_split_long_sentence(sent, limit))

    merged: list[str] = []
    i = 0
    while i < len(raw_chunks):
        cur = raw_chunks[i]
        if len(cur.split()) <= 3:
            if i + 1 < len(raw_chunks) and len(cur) + len(raw_chunks[i + 1]) + 1 <= limit:
                merged.append(f"{cur} {raw_chunks[i + 1]}")
                i += 2
                continue
            if merged and len(merged[-1]) + len(cur) + 1 <= limit + 30:
                merged[-1] = f"{merged[-1]} {cur}"
                i += 1
                continue
        merged.append(cur)
        i += 1
    return merged or [cleaned]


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


def find_tts_python(explicit: Path | str | None = None, env_name: str = DEFAULT_TTS_ENV_NAME) -> Path:
    """Locate the Python interpreter for the isolated `paper2vid-tts` GPU conda/mamba environment."""
    candidates: list[Path] = []
    if explicit:
        candidates.append(Path(explicit).expanduser())
    env_override = os.environ.get("PAPER2VID_TTS_PYTHON", "").strip()
    if env_override:
        candidates.append(Path(env_override).expanduser())

    # Sibling of the currently running conda/mamba env (e.g. .../envs/paper2vid -> .../envs/paper2vid-tts)
    cur_env = Path(sys.executable).resolve().parent.parent
    candidates.append(cur_env.parent / env_name / "bin" / "python")

    home = Path.home()
    for base in (
        home / "miniforge3" / "envs",
        home / "mambaforge" / "envs",
        home / "miniconda3" / "envs",
        home / "anaconda3" / "envs",
        home / ".conda" / "envs",
        home / ".local" / "share" / "mamba" / "envs",
    ):
        candidates.append(base / env_name / "bin" / "python")

    for cand in candidates:
        if cand.is_file() and os.access(cand, os.X_OK):
            return cand

    conda_exe = os.environ.get("CONDA_EXE") or shutil.which("conda") or shutil.which("mamba")
    if conda_exe:
        try:
            proc = subprocess.run([conda_exe, "env", "list", "--json"], capture_output=True, text=True, timeout=10)
            if proc.returncode == 0:
                for env_path in json.loads(proc.stdout).get("envs", []):
                    p = Path(env_path)
                    if p.name == env_name:
                        py = p / "bin" / "python"
                        if py.is_file():
                            return py
        except Exception:
            pass

    raise FileNotFoundError(
        f"Could not locate the `{env_name}` sidecar Python interpreter. "
        f"Create it from `05_admin/environment_gpu_tts.yml` or pass `--tts-python /path/to/{env_name}/bin/python`."
    )


def resolve_voice_ref(raw_path: str | None, search_roots: list[Path]) -> str | None:
    """Resolve an optional voice reference audio clip across storyboard, project, and 01_data/voices paths."""
    if not raw_path:
        return None
    cand = Path(raw_path).expanduser()
    if cand.is_absolute():
        if cand.is_file():
            return str(cand.resolve())
        raise FileNotFoundError(f"Voice reference file not found: {cand}")
    for root in search_roots:
        joined = (root / cand).resolve()
        if joined.is_file():
            return str(joined)
    searched = ", ".join(str(r) for r in search_roots)
    raise FileNotFoundError(f"Could not locate voice reference '{raw_path}'. Searched: {searched}")


class TTSBackend(ABC):
    """Uniform interface for scene-level batch TTS synthesis."""

    name: str

    @abstractmethod
    def synthesize_batch(self, requests: list[SceneSynthesisRequest], target_sr: int) -> BatchSynthesisOutput:
        """Synthesize normalized mono float32 audio at `target_sr` for every request in `requests`."""


class KokoroBackend(TTSBackend):
    """Fast local CPU neural TTS using Kokoro-82M ONNX with optional weighted style blending."""

    name = "kokoro"

    def __init__(self, model_dir: Path = DEFAULT_MODEL_DIR) -> None:
        model_dir = model_dir.expanduser().resolve()
        onnx_path = model_dir / "kokoro-v1.0.onnx"
        voices_path = model_dir / "voices-v1.0.bin"
        if not onnx_path.is_file() or not voices_path.is_file():
            raise FileNotFoundError(
                f"Kokoro v1.0 model files not found in {model_dir}. "
                "Expected kokoro-v1.0.onnx and voices-v1.0.bin."
            )
        self.model_dir = model_dir
        self._kokoro = Kokoro(str(onnx_path), str(voices_path))

    def synthesize_one(self, req: SceneSynthesisRequest, target_sr: int = DEFAULT_SAMPLE_RATE) -> tuple[np.ndarray, str]:
        resolved_lang = infer_lang_for_voice(req.voice, req.lang)
        voice_style = resolve_voice_style(self._kokoro, req.voice)
        chunks = chunk_text_for_backend(req.tts_text, backend="kokoro")
        rendered: list[np.ndarray] = []
        gap = np.zeros(int(round(0.11 * target_sr)), dtype=np.float32)
        for idx, chunk in enumerate(chunks):
            samples, sr = self._kokoro.create(chunk, voice=voice_style, speed=req.speed, lang=resolved_lang)
            samples = resample_audio(np.asarray(samples, dtype=np.float32), int(sr), target_sr)
            samples = trim_edge_silence(samples, target_sr)
            rendered.append(samples)
            if idx < len(chunks) - 1:
                rendered.append(gap)
        merged = np.concatenate(rendered) if rendered else np.zeros(target_sr, dtype=np.float32)
        return normalize_scene_rms(merged), resolved_lang

    def synthesize_batch(self, requests: list[SceneSynthesisRequest], target_sr: int) -> BatchSynthesisOutput:
        out = BatchSynthesisOutput(metadata={"backend": self.name, "model_dir": str(self.model_dir)})
        for req in requests:
            wav, resolved_lang = self.synthesize_one(req, target_sr=target_sr)
            out.waveforms[req.index] = wav
            out.resolved_langs[req.index] = resolved_lang
        return out


class SubprocessGPUBackend(TTSBackend):
    """Runs Chatterbox or F5-TTS inside the isolated `paper2vid-tts` Python environment in one batch call."""

    def __init__(
        self,
        backend_name: str,
        tts_python: Path | str | None = None,
        device: str = "auto",
        search_roots: list[Path] | None = None,
        sentence_pause_sec: float = 0.18,
    ) -> None:
        if backend_name not in ("chatterbox", "f5"):
            raise ValueError(f"Unsupported GPU TTS backend: '{backend_name}'.")
        self.name = backend_name
        self.tts_python = find_tts_python(tts_python)
        self.device = device
        self.search_roots = search_roots or [PROJECT_ROOT, DATA_DIR, DEFAULT_VOICES_DIR]
        self.sentence_pause_sec = sentence_pause_sec

    def synthesize_batch(self, requests: list[SceneSynthesisRequest], target_sr: int) -> BatchSynthesisOutput:
        if not WORKER_SCRIPT.is_file():
            raise FileNotFoundError(f"GPU TTS worker script missing: {WORKER_SCRIPT}")

        with tempfile.TemporaryDirectory(prefix=f"paper2vid_{self.name}_") as tmp:
            tmp_dir = Path(tmp)
            jobs: list[dict[str, Any]] = []
            scene_job_map: dict[int, list[tuple[str, Path]]] = {}
            chunk_counter = 0

            for req in requests:
                chunks = chunk_text_for_backend(req.tts_text, backend=self.name)
                resolved_ref = resolve_voice_ref(req.voice_ref, self.search_roots)
                exaggeration = (
                    req.exaggeration if req.exaggeration is not None else DEFAULT_CHATTERBOX_EXAGGERATION
                )
                cfg_weight = req.cfg_weight if req.cfg_weight is not None else DEFAULT_CHATTERBOX_CFG_WEIGHT
                scene_entries: list[tuple[str, Path]] = []
                for c_idx, chunk in enumerate(chunks):
                    job_id = f"s{req.index:02d}_c{c_idx:02d}_{req.scene_id}"
                    wav_path = tmp_dir / "chunks" / f"{job_id}.wav"
                    jobs.append(
                        {
                            "id": job_id,
                            "text": chunk,
                            "out_wav": str(wav_path),
                            "voice_ref": resolved_ref,
                            "exaggeration": exaggeration,
                            "cfg_weight": cfg_weight,
                            "speed": req.speed,
                            "seed": req.seed + chunk_counter,
                        }
                    )
                    scene_entries.append((job_id, wav_path))
                    chunk_counter += 1
                scene_job_map[req.index] = scene_entries

            in_manifest = tmp_dir / "jobs.json"
            out_manifest = tmp_dir / "results.json"
            in_manifest.write_text(json.dumps({"jobs": jobs}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

            cmd = [
                str(self.tts_python),
                str(WORKER_SCRIPT),
                "--backend",
                self.name,
                "--manifest",
                str(in_manifest),
                "--out-manifest",
                str(out_manifest),
                "--device",
                self.device,
            ]
            subprocess.run(cmd, check=True)
            worker_summary = json.loads(out_manifest.read_text(encoding="utf-8"))

            gap = np.zeros(int(round(self.sentence_pause_sec * target_sr)), dtype=np.float32)
            out = BatchSynthesisOutput(
                metadata={
                    "backend": self.name,
                    "tts_python": str(self.tts_python),
                    "chunk_count": len(jobs),
                    **{k: v for k, v in worker_summary.items() if k != "jobs"},
                }
            )
            for req in requests:
                parts: list[np.ndarray] = []
                entries = scene_job_map[req.index]
                for idx, (_job_id, wav_path) in enumerate(entries):
                    samples, sr = sf.read(str(wav_path), dtype="float32")
                    if samples.ndim > 1:
                        samples = samples.mean(axis=1)
                    samples = resample_audio(samples, int(sr), target_sr)
                    if self.name == "chatterbox" and abs(req.speed - 1.0) > 0.01:
                        samples = _apply_atempo(samples, target_sr, req.speed)
                    parts.append(samples)
                    if idx < len(entries) - 1 and gap.size > 0:
                        parts.append(gap)
                merged = np.concatenate(parts) if parts else np.zeros(target_sr, dtype=np.float32)
                out.waveforms[req.index] = normalize_scene_rms(merged)
                out.resolved_langs[req.index] = (req.lang or "en").lower()
            return out


def create_tts_backend(
    backend_name: str,
    model_dir: Path = DEFAULT_MODEL_DIR,
    tts_python: Path | str | None = None,
    tts_device: str = "auto",
    search_roots: list[Path] | None = None,
) -> TTSBackend:
    """Instantiate the requested TTS backend implementation."""
    normalized = backend_name.strip().lower()
    if normalized == "kokoro":
        return KokoroBackend(model_dir=model_dir)
    if normalized in ("chatterbox", "f5"):
        return SubprocessGPUBackend(
            backend_name=normalized,
            tts_python=tts_python,
            device=tts_device,
            search_roots=search_roots,
        )
    raise ValueError(f"Unknown TTS backend '{backend_name}'. Choose from: kokoro, chatterbox, f5.")
