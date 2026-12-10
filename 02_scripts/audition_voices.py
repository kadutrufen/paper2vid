#!/usr/bin/env python3
"""Generate normalized Kokoro-82M voice comparison WAV clips and a concatenated audition_reel.mp3."""

from __future__ import annotations

import argparse
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import numpy as np
import soundfile as sf
from kokoro_onnx import Kokoro

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from src import (
    DEFAULT_MODEL_DIR,
    DEFAULT_PRONUNCIATION_PATH,
    DEFAULT_SAMPLE_RATE,
    DEFAULT_VOICE_AUDITIONS_DIR,
)
from src.generate_audio import (
    find_ffmpeg,
    load_pronunciation_map,
    master_loudnorm,
    synthesize_text,
)

DEFAULT_SAMPLE_TEXT = (
    "Standard transformers stall when reading hundred-page manuscripts because dense attention scales quadratically. "
    "By gating low-energy frequencies first, SOTA recall holds above ninety-four percent while cutting memory by sixty-four percent."
)

PRESET_VOICES: list[tuple[str, str, str]] = [
    ("01_af_heart", "af_heart", "Option one: A F Heart."),
    ("02_af_bella", "af_bella", "Option two: A F Bella."),
    ("03_am_fenrir", "am_fenrir", "Option three: A M Fenrir."),
    ("04_am_puck", "am_puck", "Option four: A M Puck."),
    ("05_am_echo", "am_echo", "Option five: A M Echo."),
    ("06_bm_george", "bm_george", "Option six: B M George."),
    ("07_bm_daniel", "bm_daniel", "Option seven: B M Daniel."),
    ("08_bm_lewis", "bm_lewis", "Option eight: B M Lewis."),
    (
        "09_blend_af_heart_65_af_bella_35",
        "af_heart:0.65,af_bella:0.35",
        "Option nine: blend, sixty-five percent A F Heart, thirty-five percent A F Bella.",
    ),
    (
        "10_blend_am_fenrir_60_bm_george_40",
        "am_fenrir:0.6,bm_george:0.4",
        "Option ten: blend, sixty percent A M Fenrir, forty percent B M George.",
    ),
]


def _make_marker_chime(sr: int) -> np.ndarray:
    dur = 0.14
    t = np.linspace(0.0, dur, int(sr * dur), endpoint=False)
    env = np.clip(t / 0.008, 0.0, 1.0) * np.exp(-t / 0.042)
    tone = 0.16 * (np.sin(2.0 * np.pi * 660.0 * t) + 0.35 * np.sin(2.0 * np.pi * 990.0 * t)) * env
    return tone.astype(np.float32)


def build_auditions(
    output_dir: Path = DEFAULT_VOICE_AUDITIONS_DIR,
    model_dir: Path = DEFAULT_MODEL_DIR,
    pronunciation_path: Path = DEFAULT_PRONUNCIATION_PATH,
    text: str = DEFAULT_SAMPLE_TEXT,
    speed: float = 1.04,
    announcer_voice: str = "am_michael",
) -> Path:
    """Render each preset/blended voice clip as WAV and concatenate them into audition_reel.mp3."""
    model_dir = model_dir.expanduser().resolve()
    onnx_path = model_dir / "kokoro-v1.0.onnx"
    voices_path = model_dir / "voices-v1.0.bin"
    if not onnx_path.is_file() or not voices_path.is_file():
        raise FileNotFoundError(f"Kokoro model files not found in {model_dir}.")

    output_dir = output_dir.expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    pron_map = load_pronunciation_map(pronunciation_path)
    sr = DEFAULT_SAMPLE_RATE

    t0 = time.perf_counter()
    print(f"[audition_voices] Loading Kokoro-82M from {model_dir}...")
    kokoro = Kokoro(str(onnx_path), str(voices_path))

    chime = _make_marker_chime(sr)
    gap_after_chime = np.zeros(int(sr * 0.14), dtype=np.float32)
    gap_after_slate = np.zeros(int(sr * 0.32), dtype=np.float32)
    gap_between = np.zeros(int(sr * 0.72), dtype=np.float32)
    reel_parts: list[np.ndarray] = [np.zeros(int(sr * 0.25), dtype=np.float32)]

    for slug, voice_spec, announcement in PRESET_VOICES:
        slate_audio, _, _, _ = synthesize_text(
            kokoro=kokoro,
            text=announcement,
            voice_spec=announcer_voice,
            speed=1.08,
            target_sr=sr,
        )
        clip_audio, resolved_lang, _, _ = synthesize_text(
            kokoro=kokoro,
            text=text,
            voice_spec=voice_spec,
            speed=speed,
            target_sr=sr,
            pron_map=pron_map,
        )
        clip_wav = output_dir / f"{slug}.wav"
        sf.write(str(clip_wav), clip_audio, sr, subtype="PCM_16")
        master_loudnorm(clip_wav, sample_rate=sr, expected_samples=int(clip_audio.size))
        leveled_clip, _ = sf.read(str(clip_wav), dtype="float32")
        print(f"  - {clip_wav.name} ({leveled_clip.size / sr:.2f}s, spec='{voice_spec}', lang={resolved_lang})")

        reel_parts.extend([chime, gap_after_chime, slate_audio * 0.85, gap_after_slate, leveled_clip, gap_between])

    reel_audio = np.concatenate(reel_parts)
    reel_mp3 = output_dir / "audition_reel.mp3"
    ffmpeg = find_ffmpeg()

    with tempfile.NamedTemporaryFile(dir=str(output_dir), suffix=".wav", delete=False) as tmp:
        tmp_wav = Path(tmp.name)

    try:
        sf.write(str(tmp_wav), reel_audio, sr, subtype="PCM_16")
        stats = master_loudnorm(tmp_wav, sample_rate=sr)
        subprocess.run(
            [
                ffmpeg,
                "-hide_banner",
                "-y",
                "-i",
                str(tmp_wav),
                "-ar",
                "44100",
                "-ac",
                "1",
                "-c:a",
                "libmp3lame",
                "-b:a",
                "192k",
                str(reel_mp3),
            ],
            capture_output=True,
            text=True,
            check=True,
        )
    finally:
        tmp_wav.unlink(missing_ok=True)

    elapsed = time.perf_counter() - t0
    print(
        f"[audition_voices] Wrote {reel_mp3} "
        f"({reel_audio.size / sr:.1f}s, {reel_mp3.stat().st_size / (1024 * 1024):.2f} MB, "
        f"{stats['output_lufs']:.1f} LUFS) in {elapsed:.2f}s"
    )
    return reel_mp3


def main() -> None:
    parser = argparse.ArgumentParser(description="Synthesize Kokoro voice audition clips and audition_reel.mp3.")
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_VOICE_AUDITIONS_DIR, help="Destination directory.")
    parser.add_argument("--model-dir", type=Path, default=DEFAULT_MODEL_DIR, help="Kokoro-82M model directory.")
    parser.add_argument("--pronunciation", type=Path, default=DEFAULT_PRONUNCIATION_PATH, help="Pronunciation map JSON.")
    parser.add_argument("--text", default=DEFAULT_SAMPLE_TEXT, help="2-sentence scientific test passage.")
    parser.add_argument("--speed", type=float, default=1.04, help="Speaking rate multiplier (default: 1.04).")
    parser.add_argument("--announcer", default="am_michael", help="Voice used to announce each option label.")
    args = parser.parse_args()

    build_auditions(
        output_dir=args.output_dir,
        model_dir=args.model_dir,
        pronunciation_path=args.pronunciation,
        text=args.text,
        speed=args.speed,
        announcer_voice=args.announcer,
    )


if __name__ == "__main__":
    main()
