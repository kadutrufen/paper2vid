# paper2vid — CLI & Technical Reference

A 100% local, zero-API-cost pipeline converting scientific manuscript PDFs into 2–2.5 minute 1080p/30fps dark-mode motion-graphics explainer videos (PyMuPDF + Kokoro-82M ONNX + `faster-whisper` + FFmpeg `loudnorm` + Remotion/Tailwind CSS).

- Project overview & architecture diagram: [../README.md](../README.md)
- Antigravity-native scripting & visual QA SOP: [director_workflow.md](director_workflow.md)
- Exported storyboard JSON Schema: [storyboard_schema.json](storyboard_schema.json)

## Environment & Disk Requirements

- **Runtime footprint:** ~3.2 GB total (`~1.6 GB` conda environment, `~817 MB` `02_scripts/remotion_studio/node_modules/` including `~243 MB` Chrome Headless Shell, `~338 MB` Kokoro-82M v1.0 ONNX weights, and `~464 MB` cached `faster-whisper-small.en`).
- **Hardware:** Linux `x86_64`, 8+ CPU cores and 16 GB+ RAM recommended. No GPU required (`faster-whisper` defaults to `cpu/int8` automatically when CUDA `libcudnn_ops.so.9` is not installed; override via `--device cpu|cuda`).

### Installation
```bash
# 1. Conda environment + Python packages
conda create -y -n paper2vid -c conda-forge --override-channels python=3.12 nodejs=22 ffmpeg
conda activate paper2vid
pip install pymupdf pdfplumber pillow kokoro-onnx soundfile faster-whisper pydantic
# Or install the exported snapshot:
# pip install -r 05_admin/requirements.txt

# 2. Kokoro-82M v1.0 ONNX model & voice embeddings
mkdir -p 01_data/models/kokoro
curl -fL -o 01_data/models/kokoro/kokoro-v1.0.onnx \
  https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/kokoro-v1.0.onnx
curl -fL -o 01_data/models/kokoro/voices-v1.0.bin \
  https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/voices-v1.0.bin

# 3. Remotion studio dependencies & Chrome Headless Shell
(cd 02_scripts/remotion_studio && npm install && npx remotion browser ensure)
```

> **Note on `espeak-ng`:** `kokoro-onnx` bundles `libespeak-ng` and voice data via `espeakng-loader`, so TTS works without a system install. Optional Ubuntu/Debian install: `sudo apt-get update && sudo apt-get install -y espeak-ng`.

## Directory Layout

```text
paper2vid/
├── README.md                        # Portfolio overview & quick start
├── AGENTS.md                        # Concise agent bootstrap pointing to 03_docs/director_workflow.md
├── 01_data/
│   ├── pdfs/                        # Input scientific manuscript PDFs (ignored except .gitkeep)
│   ├── models/kokoro/               # kokoro-v1.0.onnx and voices-v1.0.bin (ignored)
│   ├── sfx/                         # Procedural 48 kHz stereo micro-SFX (bloom_riser, transition_whoosh, card_tick, callout_lock, metric_pop)
│   ├── bgm/                         # Bundled CC0 dark_ambient_loop.mp3 + SOURCES.md (extra tracks ignored)
│   ├── samples/                     # 6-template test_storyboard.json and sample_figure.png
│   └── pronunciation.json           # Default scientific TTS pronunciation map
├── 02_scripts/
│   ├── run_pipeline.py              # End-to-end CLI orchestrator
│   ├── audition_voices.py           # Generates preset/blend comparison clips + audition_reel.mp3
│   ├── src/
│   │   ├── extract_pdf.py           # Text, raster figures (>= 400x300), and 120 DPI page previews
│   │   ├── crop_figure.py           # 300 DPI normalized (0..1) PDF vector figure cropper
│   │   ├── storyboard_schema.py     # Pydantic v2 schema, validator, schema export, optional Ollama draft
│   │   ├── generate_audio.py        # Kokoro TTS + blending + auto-lang + loudnorm + BGM mix + Whisper align
│   │   ├── render_video.py          # Asset staging, optional ducked BGM mix, SFX wiring, Remotion render
│   │   └── make_contact_sheet.py    # 2x3 / 2x4 labeled QA contact sheets + resolved beat-frame table
│   └── remotion_studio/             # Remotion 4 + TypeScript + Tailwind CSS + local Inter/JetBrains Mono
├── 03_docs/
│   ├── README.md                    # This file
│   ├── director_workflow.md         # Full AGY Director SOP
│   └── storyboard_schema.json       # Exported JSON Schema for storyboard.json
├── 04_results/                      # Generated per-paper artifacts & voice auditions (ignored except .gitkeep)
└── 05_admin/
    ├── environment.yml              # Portable conda environment export (paper2vid)
    └── requirements.txt             # Pinned pip package snapshot (paper2vid)
```

## Core Commands

### 1. Audition Kokoro Voices & Blends
```bash
python 02_scripts/audition_voices.py
```
Writes individual `-16 LUFS` WAV samples and an announced reel to `04_results/voice_auditions/audition_reel.mp3` covering `af_heart`, `af_bella`, `am_fenrir`, `am_puck`, `am_echo`, `bm_george`, `bm_daniel`, `bm_lewis`, `af_heart:0.65,af_bella:0.35`, and `am_fenrir:0.6,bm_george:0.4`.

### 2. Extract a Manuscript PDF
```bash
python 02_scripts/run_pipeline.py --pdf 01_data/pdfs/my_paper.pdf --paper-id my_paper
```
- Writes structured text to `04_results/my_paper/paper_extracted.json`
- Saves deduplicated raster images (`>= 400×300 px`) to `04_results/my_paper/figures/`
- Renders 120 DPI page previews to `04_results/my_paper/pages/` (`--no-render-pages` to skip, `--page-dpi` to adjust, `--extract-tables` to include `pdfplumber` tables)

### 3. Crop Vector Figures or Subpanels
```bash
python 02_scripts/src/crop_figure.py \
  --pdf 01_data/pdfs/my_paper.pdf \
  --page 3 \
  --bbox 0.08,0.12,0.92,0.56 \
  --dpi 300 \
  [--pad 0.01] \
  --out 04_results/my_paper/figures/hero_fig1.png
```

### 4. Validate or Export the Storyboard Schema
```bash
python 02_scripts/src/storyboard_schema.py --validate 04_results/my_paper/storyboard.json
python 02_scripts/src/storyboard_schema.py --export-schema 03_docs/storyboard_schema.json
```

### 5. Render the 1080p/30fps Explainer Video
```bash
python 02_scripts/run_pipeline.py \
  --paper-id my_paper \
  --storyboard 04_results/my_paper/storyboard.json \
  --bgm 01_data/bgm/dark_ambient_loop.mp3
```

Key CLI flags:
- `--tts-backend` — TTS engine: `kokoro` (fast CPU default), `chatterbox` (expressive local GPU via isolated `paper2vid-tts` sidecar, default `exaggeration=0.65`, `cfg_weight=0.35`), or `f5`. Override interpreter path with `--tts-python` (auto-discovered by default) and device with `--tts-device auto|cuda|cpu`.
- `--voice-ref` — Optional 10–15 s WAV inside `01_data/voices/` for zero-shot GPU voice cloning (ignored by git).
- `--exaggeration` / `--cfg-weight` / `--seed` — Chatterbox expressiveness (default `0.65`), CFG/pacing guidance (default `0.35`), and deterministic base seed (default `42`).
- `--voice` — Kokoro voice ID or normalized weighted blend. Storyboard default is **`af_heart:0.65,af_bella:0.35`** (`af_`/`am_` primary voices auto-select `en-us`; `bf_`/`bm_` select `en-gb`). Curated shortlist: `af_heart`, `af_bella`, `af_heart:0.65,af_bella:0.35`, `am_fenrir:0.6,bm_george:0.4`. Individual scenes in `storyboard.json` may also override `tts_backend`, `voice`, `voice_ref`, `exaggeration`, `cfg_weight`, `speed`, and `lang`.
- `--lang` — Override auto-detected Kokoro language code (`en-us` / `en-gb`).
- `--speed` — Override speech rate multiplier (typically `1.04–1.08`).
- `--pronunciation` — Base pronunciation dictionary JSON (default: `01_data/pronunciation.json`). Storyboard-level `pronunciation_map` merges on top; substitutions affect Kokoro TTS input only while captions restore canonical spelling (including hyphen-joined Whisper tokens such as `state-of-the-art` → `SOTA`).
- `--target-lufs` — Two-pass linear FFmpeg EBU R128 mastering target (default: `-16.0` LUFS, `-1.5` dBTP).
- `--bgm` / `--bgm-duck-db` — Loops or trims a music track to narration length, loudness-normalizes it, attenuates it beneath narration (default: `-28.0 dB`) with smooth fade-in/out, and writes `audio/narration_with_bgm.wav` without modifying dry `narration.wav`. See [../01_data/bgm/SOURCES.md](../01_data/bgm/SOURCES.md) for the bundled CC0 `dark_ambient_loop.mp3`.
- `--no-sfx` — Mute procedural 48 kHz stereo micro-SFX (`bloom_riser.wav`, `transition_whoosh.wav`, `card_tick.wav`, `callout_lock.wav`, `metric_pop.wav`).
- `--skip-audio` — Reuse existing `audio/narration.wav` and `timing.json` when adjusting visuals, colors, or callouts.
- `--crf` / `--concurrency` / `--gl` — Forwarding knobs for `npx remotion render` (defaults: `--crf 18`, `--gl angle`).

### 6. Run the 6-Template Smoke Test
```bash
python 02_scripts/run_pipeline.py \
  --storyboard 01_data/samples/test_storyboard.json \
  --paper-id smoke_test \
  --bgm 01_data/bgm/dark_ambient_loop.mp3
```

### Optional: Legacy Local Ollama Drafting
The default workflow is authoring `storyboard.json` directly via [director_workflow.md](director_workflow.md). Local Ollama JSON drafting remains available if requested:
```bash
python 02_scripts/run_pipeline.py --pdf 01_data/pdfs/my_paper.pdf --paper-id my_paper --use-ollama --ollama-model llama3.1:8b
```

## Development & Verification Commands
```bash
# Remotion TypeScript typecheck
(cd 02_scripts/remotion_studio && npm run typecheck)

# Launch interactive Remotion Studio preview
(cd 02_scripts/remotion_studio && npm run studio)

# Python syntax check
python -m py_compile 02_scripts/run_pipeline.py 02_scripts/audition_voices.py 02_scripts/src/*.py
```

## Known Limitations & Implementation Notes
- **Kokoro prosody:** Dense scientific clauses, rare species/gene names, and abbreviations can need per-paper `pronunciation_map` tuning and short, punchy narration sentences.
- **Manual visual QA:** Hero figure cropping (`crop_figure.py`) and normalized `callout_point` placement are authored manually; extract one frame per rendered scene with `ffmpeg` to confirm labels and legends stay unobstructed during Ken Burns zoom.
- **PDF extraction heuristics:** Title/abstract/section segmentation relies on embedded PDF text and font-size distribution (no OCR for scanned manuscripts).
- **Static BGM ducking:** Background music is attenuated uniformly (`--bgm-duck-db`) with intro/outro fades rather than sidechain-compressed per spoken word.
- **English alignment default:** `faster-whisper` runs with `small.en` and `language="en"`; multilingual papers require switching both the model and language parameter.
- **`faster-whisper` + PyAV 19:** `generate_audio.py` passes band-limited FFT-resampled 16 kHz NumPy arrays straight into `whisper.transcribe()` so alignment does not invoke PyAV's `decode_audio()` helper (which fails on `av >= 19` due to the removed `metadata_errors` keyword).
