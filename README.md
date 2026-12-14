# paper2vid

A **100% local, zero-API-cost** pipeline that turns scientific manuscript PDFs into 2–2.5 minute **1080p / 30 fps** dark-mode motion-graphics explainer videos covering state of the art, the research gap, hero figures, and key quantitative findings.

Built with **PyMuPDF**, **Kokoro-82M ONNX**, **faster-whisper**, **FFmpeg**, and **Remotion + Tailwind CSS**, and designed around an **AGY-native Director workflow** (`AGENTS.md` + `03_docs/director_workflow.md`) where your coding agent reads the extracted paper, visually inspects figures and page thumbnails, crops high-DPI vector panels, authors a validated `storyboard.json`, renders the video, and visually checks keyframes per scene. *(An optional local Ollama drafting helper is also included for fully unattended drafts.)*

```mermaid
flowchart LR
    PDF["Manuscript PDF"] --> EXT["extract_pdf.py\nPyMuPDF text, raster figs\n& 120 DPI page previews"]
    EXT --> CROP["crop_figure.py (optional)\n300 DPI vector crops"]
    EXT --> SB["storyboard.json\nAGY Director (or Ollama)\nPydantic v2 validated"]
    CROP --> SB
    SB --> AUD["generate_audio.py\nKokoro-82M TTS + loudnorm\n-16 LUFS + faster-whisper"]
    AUD --> REN["render_video.py\nRemotion + Tailwind CSS\nSFX + ducked BGM (-28 dB)"]
    REN --> MP4["output.mp4\n1080p / 30 fps H.264 + AAC"]
```

## Highlights

- **Dark-mode 2D/2.5D motion graphics** (`#0A0E17` obsidian stage, drifting micro-grid and receding perspective floor, dynamic domain-tinted radial glows, frosted glassmorphic cards, spring-physics entrances, segmented top chapter progress bar, and locally bundled **Inter** + **JetBrains Mono** fonts for offline rendering).
- **6 reusable Remotion templates**: `title_card`, `sota_cards`, `gap_split`, `figure_spotlight` (Ken Burns zoom + mathematically locked pulsing reticle, SVG leader line, and floating callout badge), `key_metrics` (animated count-up cards with comparison deltas), and `outro` (numbered takeaways + source citation plaque).
- **Pluggable local TTS (`kokoro` CPU + `chatterbox` GPU sidecar)**: Defaults to fast CPU Kokoro-82M (`af_heart:0.65,af_bella:0.35`, auto-selecting `en-us` for `af_`/`am_` and `en-gb` for `bf_`/`bm_`) with weighted voice blending (`am_fenrir:0.6,bm_george:0.4`) and an audition reel script (`02_scripts/audition_voices.py`). For expressive documentary prosody, pass `--tts-backend chatterbox` to run `ChatterboxTTS` inside the isolated `paper2vid-tts` CUDA sidecar environment (`05_admin/environment_gpu_tts.yml`, default `exaggeration=0.65`, `cfg_weight=0.35`, two-phase `bfloat16`/`fp32` staging using ~1.2 GB peak VRAM, optional `--voice-ref` cloning from `01_data/voices/`), releasing 100% of VRAM on exit. Includes per-scene transcript fidelity diff warnings and backend/voice overrides.
- **Scientific pronunciation overrides with intact captions**: Merges storyboard-specific `pronunciation_map` atop `01_data/pronunciation.json` (49 common terms like `SOTA`, `mRNA`, `RNA-seq`, `p <`) for **TTS input only**, while prompting `faster-whisper` with original text and restoring canonical scientific tokens (including hyphen-joined Whisper outputs such as `state-of-the-art` → `SOTA`) inside synced bottom-third word-highlighted captions.
- **Word-exact beat sync, transitions & micro-SFX**: Cards, `gap_split` shifts, figure callouts (with targeted `focus_zoom`), `key_metrics` count-ups, and `outro` takeaways accept optional `trigger_word` cues matched to exact `timing.json` frames via `beatSync.ts` (backward compatible with plain string bullets). Paired with continuous parallax camera motion, 10–11 frame `bloom_flash` / `zoom_push` / `slide_pan` / `cross_fade` cuts, two-pass linear FFmpeg EBU R128 `loudnorm` (`-16.0 LUFS` / `-1.5 dBTP`), 5 bundled 48 kHz stereo procedural SFX WAVs (`bloom_riser.wav`, `transition_whoosh.wav`, `card_tick.wav`, `callout_lock.wav`, `metric_pop.wav`), optional `--bgm` ducked to `-28 dB` (seamless 60 s CC0 `01_data/bgm/dark_ambient_loop.mp3` included), and `make_contact_sheet.py` for 2×4 labeled per-scene QA sheets.
- **Vector-friendly PDF ingestion**: Extracts deduplicated embedded raster figures (`>= 400×300 px`, CMYK/alpha normalized to RGB with nearest caption matching), renders 120 DPI page previews for inspecting vector-only charts, and crops arbitrary normalized `(0..1)` regions at 300 DPI.

## Requirements & Disk Footprint

Tested on Linux (`x86_64`, Ubuntu) with CPU inference and headless Chrome rendering (no dedicated GPU or paid API keys required; `faster-whisper` runs automatically in `cpu/int8` mode when CUDA `libcudnn_ops.so.9` is unavailable).

| Component | Measured Size | Notes |
| --- | ---: | --- |
| `paper2vid` conda environment | ~1.6 GB | Python 3.12, Node.js 22, FFmpeg, and Python deps |
| `02_scripts/remotion_studio/node_modules/` | ~817 MB | Includes ~243 MB Chrome Headless Shell (`.remotion/`) |
| `01_data/models/kokoro/` | ~338 MB | `kokoro-v1.0.onnx` (311 MB) + `voices-v1.0.bin` (27 MB) |
| `faster-whisper` (`small.en`) HF cache | ~464 MB | Auto-downloaded on first alignment run |
| **Total local footprint** | **~3.2 GB** | Plus rendered outputs under `04_results/` |

**Hardware guidance:** 8+ CPU cores and 16 GB+ RAM recommended for smooth multi-worker Remotion rendering (`--concurrency`). For reference, on a 20-thread Intel Core Ultra 7 255HX laptop running at `8×` concurrency, a 2m 21s (4,229-frame) 1080p/30fps render takes ~2.7 min (~3.4 min end-to-end including Kokoro TTS, `loudnorm`, and Whisper alignment).

## Setup

### 1. Create the conda environment and install Python dependencies
```bash
conda create -y -n paper2vid -c conda-forge --override-channels python=3.12 nodejs=22 ffmpeg
conda activate paper2vid
pip install pymupdf pdfplumber pillow kokoro-onnx soundfile faster-whisper pydantic
# Or match the tested snapshot:
# pip install -r 05_admin/requirements.txt
```

> **Note on `espeak-ng`:** `kokoro-onnx` installs the `espeakng-loader` wheel, which bundles `libespeak-ng` and voice data so TTS works out of the box on Linux. To also install the system CLI on Ubuntu/Debian:
> ```bash
> sudo apt-get update && sudo apt-get install -y espeak-ng
> ```

### 2. Download Kokoro-82M v1.0 ONNX weights
```bash
mkdir -p 01_data/models/kokoro
curl -fL -o 01_data/models/kokoro/kokoro-v1.0.onnx \
  https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/kokoro-v1.0.onnx
curl -fL -o 01_data/models/kokoro/voices-v1.0.bin \
  https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/voices-v1.0.bin
```

### 3. Install Remotion dependencies and Chrome Headless Shell
```bash
cd 02_scripts/remotion_studio
npm install
npx remotion browser ensure
cd ../..
```

## Quick Start

### Smoke test (all 6 scene templates, ~39 s)
```bash
conda activate paper2vid
python 02_scripts/run_pipeline.py \
  --storyboard 01_data/samples/test_storyboard.json \
  --paper-id smoke_test \
  --bgm 01_data/bgm/dark_ambient_loop.mp3
```
Output is written to `04_results/smoke_test/output.mp4`.

### Audition voices and weighted blends
```bash
python 02_scripts/audition_voices.py
```
Generates 10 `-16 LUFS` WAV samples (`af_heart`, `af_bella`, `am_fenrir`, `am_puck`, `am_echo`, `bm_george`, `bm_daniel`, `bm_lewis`, plus two blends) and a narrated `04_results/voice_auditions/audition_reel.mp3`.

### Full manuscript workflow
Place a PDF inside `01_data/pdfs/` and either ask your agent to *"turn `01_data/pdfs/<paper>.pdf` into a video"* (following [03_docs/director_workflow.md](03_docs/director_workflow.md)), or run each step manually:

```bash
# 1. Extract text, raster figures (>= 400x300), and 120 DPI page previews
python 02_scripts/run_pipeline.py --pdf 01_data/pdfs/my_paper.pdf --paper-id my_paper

# 2. (Optional) Crop a vector figure or subpanel at 300 DPI using normalized 0..1 coordinates
python 02_scripts/src/crop_figure.py \
  --pdf 01_data/pdfs/my_paper.pdf \
  --page 3 \
  --bbox 0.08,0.12,0.92,0.56 \
  --dpi 300 \
  --out 04_results/my_paper/figures/hero_fig1.png

# 3. Author 04_results/my_paper/storyboard.json (see 03_docs/storyboard_schema.json) and validate
python 02_scripts/src/storyboard_schema.py --validate 04_results/my_paper/storyboard.json

# 4. Synthesize mastered audio (-16 LUFS), align captions, and render 1080p/30fps MP4
python 02_scripts/run_pipeline.py \
  --paper-id my_paper \
  --storyboard 04_results/my_paper/storyboard.json \
  --voice "af_heart:0.65,af_bella:0.35" \
  --bgm 01_data/bgm/dark_ambient_loop.mp3 \
  --bgm-duck-db -28.0
```

Add `--skip-audio` on subsequent renders to iterate rapidly on headlines, colors, or `callout_point` coordinates without regenerating audio or Whisper alignments. For local Ollama fallback drafting (e.g. `llama3.1:8b`), pass `--use-ollama` during step 1. See [03_docs/README.md](03_docs/README.md) for the complete flag reference.

## Repository Layout

```text
paper2vid/
├── README.md                        # Project overview and quick start
├── AGENTS.md                        # Agent instructions pointing to 03_docs/director_workflow.md
├── 01_data/
│   ├── pdfs/                        # Drop input manuscript PDFs here (ignored by git)
│   ├── models/kokoro/               # Download Kokoro v1.0 ONNX weights here (ignored by git)
│   ├── sfx/                         # Bundled procedural UI SFX (transition_whoosh.wav, metric_pop.wav)
│   ├── bgm/                         # Bundled CC0 dark_ambient_loop.mp3 + SOURCES.md (extra tracks ignored)
│   ├── samples/                     # 6-template test_storyboard.json and synthetic sample_figure.png
│   └── pronunciation.json           # Base scientific TTS pronunciation dictionary
├── 02_scripts/
│   ├── run_pipeline.py              # End-to-end CLI orchestrator
│   ├── audition_voices.py           # Preset & blended voice comparison reel generator
│   ├── src/
│   │   ├── extract_pdf.py           # PyMuPDF text, raster figure extraction, and 120 DPI page previews
│   │   ├── crop_figure.py           # 300 DPI normalized (0..1) PDF cropper
│   │   ├── storyboard_schema.py     # Pydantic v2 schema, validator, schema export, optional Ollama draft
│   │   ├── generate_audio.py        # Kokoro TTS, voice blending, auto-lang, loudnorm, BGM mix, Whisper align
│   │   └── render_video.py          # Asset staging, SFX/BGM plumbing, Remotion CLI wrapper
│   └── remotion_studio/             # Remotion 4 + TypeScript + Tailwind CSS project
├── 03_docs/
│   ├── README.md                    # Detailed CLI reference and technical notes
│   ├── director_workflow.md         # AGY-native Director SOP (extraction → scripting → visual QA)
│   └── storyboard_schema.json       # Exported JSON Schema for storyboard.json
├── 04_results/                      # Generated per-paper outputs and voice auditions (ignored by git)
└── 05_admin/
    ├── environment.yml              # Portable conda environment export (no build strings or prefix)
    └── requirements.txt             # Pinned Python package snapshot
```

## Current Limitations

- **TTS prosody on dense scientific prose:** Kokoro-82M handles concise declarative sentences naturally, but complex multi-clause sentences, rare Latin binomials, drug/gene names, or unfamiliar acronyms can have awkward stress and require custom entries in `pronunciation_map` (checking `en-gb` / `en-us` phonemization helps for new terms).
- **Manual visual QA for figure framing and callouts:** `figure_spotlight` crops, aspect-ratio padding, and normalized `callout_point` coordinates are not auto-detected from plot features—inspecting at least one extracted keyframe per rendered scene (and adjusting `--bbox` / `callout_point` with `--skip-audio`) is recommended so floating `KEY INSIGHT` badges stay off axis labels and legends.
- **PDF parsing heuristics:** `extract_pdf.py` infers title, authors, abstract, and headings from font-size statistics and common academic titles; complex multi-column magazine layouts, decorative callout headers, or scanned image-only PDFs (no OCR) may merge or skip metadata blocks.
- **No dynamic speech-aware BGM ducking:** `--bgm` applies constant loudness-matched attenuation (`--bgm-duck-db -28.0`) with intro/outro fades rather than per-phrase sidechain compression.
- **Alignment & caption recovery nuances:** Canonical spelling restoration matches normalized tokens against `applied_pairs` from `pronunciation_map`; if Whisper substitutes an unrelated homophone for a rare term, edit the caption token in `04_results/<slug>/timing.json` and re-render with `--skip-audio`.
- **Single-language alignment:** `generate_audio.py` currently passes `language="en"` to `faster-whisper` (`small.en`), so non-English narration would need a multilingual Whisper model (e.g. `--whisper-model small`) and updating the transcribe language flag.
- **PyAV 19 / `faster-whisper` workaround:** `generate_audio.py` passes band-limited FFT-resampled 16 kHz NumPy waveforms straight to `whisper.transcribe()` to avoid PyAV 19's removal of `av.open(..., metadata_errors="ignore")`.
