#!/usr/bin/env python3
"""End-to-end orchestrator for the local paper-to-video pipeline."""

from __future__ import annotations

import argparse
import shutil
import sys
import time
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from src import (
    DEFAULT_BGM_DUCK_DB,
    DEFAULT_CHATTERBOX_CFG_WEIGHT,
    DEFAULT_CHATTERBOX_EXAGGERATION,
    DEFAULT_FPS,
    DEFAULT_MODEL_DIR,
    DEFAULT_PAGE_DPI,
    DEFAULT_PAUSE_SEC,
    DEFAULT_PRONUNCIATION_PATH,
    DEFAULT_SFX_DIR,
    DEFAULT_TARGET_LUFS,
    DEFAULT_VOICE,
    DEFAULT_WHISPER_MODEL,
    DEFAULT_WORK_DIR,
)
from src.extract_pdf import extract_pdf, sanitize_paper_id
from src.generate_audio import generate_audio_and_timing
from src.render_video import render_video
from src.storyboard_schema import generate_storyboard_with_ollama, load_storyboard, save_storyboard


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Local paper-to-video pipeline (PyMuPDF -> AGY Director Storyboard -> Kokoro/Whisper/loudnorm -> Remotion)."
    )
    parser.add_argument("--pdf", type=Path, default=None, help="Path to scientific manuscript PDF (e.g. 01_data/pdfs/paper.pdf).")
    parser.add_argument("--storyboard", type=Path, default=None, help="Path to storyboard.json.")
    parser.add_argument("--paper-id", default=None, help="Output folder slug inside 04_results/.")
    parser.add_argument(
        "--results-dir",
        "--work-dir",
        dest="work_dir",
        type=Path,
        default=DEFAULT_WORK_DIR,
        help="Base results directory (default: 04_results).",
    )
    parser.add_argument("--min-width", type=int, default=400, help="Min embedded raster figure width in px (default: 400).")
    parser.add_argument("--min-height", type=int, default=300, help="Min embedded raster figure height in px (default: 300).")
    parser.add_argument("--no-render-pages", action="store_true", help="Skip 120 DPI page preview PNGs in pages/.")
    parser.add_argument("--page-dpi", type=int, default=DEFAULT_PAGE_DPI, help="DPI for page previews (default: 120).")
    parser.add_argument("--extract-tables", action="store_true", help="Also extract table previews with pdfplumber.")

    parser.add_argument("--use-ollama", action="store_true", help="Optional fallback: draft storyboard locally with Ollama.")
    parser.add_argument("--ollama-model", default="llama3.1:8b", help="Ollama model ID (default: llama3.1:8b).")
    parser.add_argument("--ollama-url", default="http://localhost:11434", help="Local Ollama server URL.")
    parser.add_argument("--accent-color", default="#38BDF8", help="Primary hex accent color for Ollama draft.")

    parser.add_argument(
        "--tts-backend",
        default=None,
        choices=["kokoro", "chatterbox", "f5"],
        help="TTS backend override ('kokoro' CPU default, 'chatterbox' GPU sidecar, or 'f5').",
    )
    parser.add_argument(
        "--tts-python",
        type=Path,
        default=None,
        help="Optional explicit path to the `paper2vid-tts` Python interpreter (auto-discovered if omitted).",
    )
    parser.add_argument("--tts-device", default="auto", choices=["auto", "cuda", "cpu"], help="GPU TTS worker device.")
    parser.add_argument("--model-dir", type=Path, default=DEFAULT_MODEL_DIR, help="Kokoro-82M v1.0 model directory.")
    parser.add_argument(
        "--pronunciation",
        type=Path,
        default=DEFAULT_PRONUNCIATION_PATH,
        help="Default pronunciation map JSON (default: 01_data/pronunciation.json).",
    )
    parser.add_argument(
        "--voice",
        default=None,
        help=f"Kokoro voice override or weighted blend (storyboard default: '{DEFAULT_VOICE}', auto en-us).",
    )
    parser.add_argument(
        "--voice-ref",
        default=None,
        help="Optional 10-15s reference WAV (e.g. 01_data/voices/ref.wav) for zero-shot GPU voice cloning.",
    )
    parser.add_argument(
        "--exaggeration",
        type=float,
        default=None,
        help=f"Chatterbox expressiveness weight (default: {DEFAULT_CHATTERBOX_EXAGGERATION:.2f}).",
    )
    parser.add_argument(
        "--cfg-weight",
        type=float,
        default=None,
        help=f"Chatterbox/F5 CFG pacing weight (default: {DEFAULT_CHATTERBOX_CFG_WEIGHT:.2f}).",
    )
    parser.add_argument("--speed", type=float, default=None, help="TTS speech speed multiplier override.")
    parser.add_argument("--lang", default=None, help="Kokoro language override ('en-us'/'en-gb'; auto-detected by default).")
    parser.add_argument("--seed", type=int, default=42, help="Base deterministic seed for GPU neural TTS.")
    parser.add_argument("--pause-sec", type=float, default=DEFAULT_PAUSE_SEC, help="Inter-scene pause duration in sec.")
    parser.add_argument("--fps", type=int, default=DEFAULT_FPS, help="Video frame rate (default: 30).")
    parser.add_argument("--target-lufs", type=float, default=DEFAULT_TARGET_LUFS, help="Target narration loudness in LUFS.")
    parser.add_argument("--whisper-model", default=DEFAULT_WHISPER_MODEL, help="faster-whisper model (default: small.en).")
    parser.add_argument("--device", default="auto", choices=["auto", "cpu", "cuda"], help="Whisper compute device.")
    parser.add_argument("--skip-audio", action="store_true", help="Reuse existing 04_results/<paper_id>/timing.json and WAV.")

    parser.add_argument("--sfx-dir", type=Path, default=DEFAULT_SFX_DIR, help="Directory with procedural UI SFX WAVs.")
    parser.add_argument("--no-sfx", action="store_true", help="Disable procedural transition, card, callout, and metric SFX.")
    parser.add_argument("--bgm", type=Path, default=None, help="Optional background music track ducked under narration.")
    parser.add_argument(
        "--bgm-duck-db",
        type=float,
        default=DEFAULT_BGM_DUCK_DB,
        help="BGM attenuation below narration level in dB (default: -28.0).",
    )

    parser.add_argument("--output", type=Path, default=None, help="Final MP4 path (default: 04_results/<paper_id>/output.mp4).")
    parser.add_argument("--crf", type=int, default=18, help="H.264 CRF quality (default: 18).")
    parser.add_argument("--concurrency", type=int, default=None, help="Remotion browser render concurrency.")
    parser.add_argument("--gl", default="angle", help="Remotion WebGL backend (default: angle).")
    args = parser.parse_args()

    if not args.pdf and not args.storyboard:
        parser.error("Provide at least --pdf <manuscript.pdf> or --storyboard <storyboard.json>.")

    pipeline_t0 = time.perf_counter()
    source_stem = args.pdf.stem if args.pdf else args.storyboard.stem
    paper_id = sanitize_paper_id(args.paper_id or source_stem)
    paper_dir = args.work_dir.expanduser().resolve() / paper_id
    paper_dir.mkdir(parents=True, exist_ok=True)

    extracted_path: Path | None = None
    if args.pdf:
        print(f"=== Stage 1/4: Extracting PDF ({args.pdf}) ===")
        extracted_path = extract_pdf(
            pdf_path=args.pdf,
            paper_id=paper_id,
            work_dir=args.work_dir,
            min_width=args.min_width,
            min_height=args.min_height,
            render_pages=not args.no_render_pages,
            page_dpi=args.page_dpi,
            include_tables=args.extract_tables,
        )
        print(f"Extracted -> {extracted_path}")

    print("=== Stage 2/4: Preparing Storyboard ===")
    work_storyboard = paper_dir / "storyboard.json"
    if args.storyboard:
        src_sb = args.storyboard.expanduser().resolve()
        sb = load_storyboard(src_sb)
        storyboard_for_render = src_sb
        if src_sb != work_storyboard:
            shutil.copy2(src_sb, work_storyboard)
        print(f"Validated storyboard '{sb.title}' ({len(sb.scenes)} scenes) from {src_sb}")
    elif args.use_ollama:
        assert extracted_path is not None
        sb = generate_storyboard_with_ollama(
            extracted_path=extracted_path,
            model=args.ollama_model,
            ollama_url=args.ollama_url,
            accent_color=args.accent_color,
            voice=args.voice or DEFAULT_VOICE,
        )
        save_storyboard(sb, work_storyboard)
        storyboard_for_render = work_storyboard
        print(f"Generated storyboard via Ollama ({args.ollama_model}) -> {work_storyboard}")
    else:
        print(
            f"\nExtraction complete:\n"
            f"  Text JSON : {extracted_path}\n"
            f"  Figures   : {paper_dir / 'figures'}\n"
            f"  Pages     : {paper_dir / 'pages'}\n\n"
            "Next (AGY Director Workflow — see 03_docs/director_workflow.md):\n"
            "  1. Inspect paper_extracted.json, figures/, and pages/ thumbnails.\n"
            "  2. Crop any vector figures at 300 DPI with 02_scripts/src/crop_figure.py.\n"
            f"  3. Author and validate {work_storyboard}.\n"
            f"  4. Render with:\n"
            f"     python 02_scripts/run_pipeline.py --paper-id {paper_id} --storyboard {work_storyboard}\n"
        )
        return

    print("=== Stage 3/4: Audio Synthesis, Loudness Mastering & Word Alignment ===")
    timing_path = paper_dir / "timing.json"
    if args.skip_audio:
        if not timing_path.is_file():
            raise FileNotFoundError(f"--skip-audio specified, but {timing_path} does not exist.")
        print(f"Reusing existing timing file: {timing_path}")
    else:
        timing_path = generate_audio_and_timing(
            storyboard_path=storyboard_for_render,
            output_dir=paper_dir,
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
            fps=args.fps,
            target_lufs=args.target_lufs,
            whisper_model_name=args.whisper_model,
            device=args.device,
        )

    print("=== Stage 4/4: Rendering 1080p Explainer Video ===")
    output_mp4 = args.output.expanduser().resolve() if args.output else (paper_dir / "output.mp4")
    final_mp4, render_sec = render_video(
        storyboard_path=storyboard_for_render,
        timing_path=timing_path,
        output_mp4=output_mp4,
        sfx_dir=args.sfx_dir,
        enable_sfx=not args.no_sfx,
        bgm_path=args.bgm,
        bgm_duck_db=args.bgm_duck_db,
        crf=args.crf,
        concurrency=args.concurrency,
        gl=args.gl,
    )

    total_sec = time.perf_counter() - pipeline_t0
    print(f"\nPipeline complete! Output: {final_mp4} (render={render_sec:.2f}s, total={total_sec:.2f}s)")


if __name__ == "__main__":
    main()
