# paper2vid — Antigravity Agent Instructions

This repository converts scientific manuscript PDFs into 2–3 minute 1080p/30fps dark-mode motion-graphics explainer videos locally (PyMuPDF + Kokoro-82M ONNX or optional GPU TTS via `paper2vid-tts` + `faster-whisper` + Remotion).

**When the user asks to "turn `<paper.pdf>` into a video"**, act directly as the Director and follow the full SOP in [03_docs/director_workflow.md](03_docs/director_workflow.md) (do **not** use Ollama unless the user explicitly asks for it).

## Spoken-Beat Narration Guardrails
- Aim for **8–15 words per sentence** (hard ceiling **~22 words** per sentence for neural TTS stability), max one clause break.
- Put **one claim or metric per beat**—never stack three numbers or parentheticals in one breath.
- Open pivots with conversational signposts (*"Here's the catch."*, *"So what changed?"*, *"One caveat matters here."*) using periods and em-dashes, not semicolons.
- Keep exact symbolic notation (`P = 0.028`, `≤ 7 cm²`, `95% CI`) in cards/captions while writing smooth spoken phrasing paired with `pronunciation_map`.

## Motion, Word-Exact Sync & Contact-Sheet QA
- **Audio-first order:** Align audio to `timing.json` first (checking stderr `WARNING transcript diff` lines), inspect word start frames, bind `trigger_word` cues (plus `callout_trigger_word`, `shift_trigger_word`, `transition`, `camera_motion`), render with `--skip-audio`, inspect contact sheets, fix, and re-render.
- **Motion discipline:** Fast clamped ease-out starts (no linear moves except slow continuous camera drift); stagger independent elements by 2–4 frames; keep Frame 0 opaque for thumbnails; hold settled text completely still ≥ 12–15 frames (and freeze the final 15 frames of the outro); trigger a meaningful visual change every 2–4 s.
- **Exact anchor cues:** Reveal cards, metrics (with count-up), `gap_split` arrow/panes, figure callout reticle + zoom, and outro takeaways on the **exact first frame** of their `trigger_word` via `beatSync.ts`.
- **Contact sheets:** Run `02_scripts/src/make_contact_sheet.py` (`--frames 8 --transitions`) and visually inspect every scene sheet before finishing.

## Repository Layout
- `01_data/` — Input PDFs (`pdfs/`), Kokoro ONNX models (`models/kokoro/`), optional zero-shot voice references (`voices/`), procedural UI SFX (`sfx/`), optional BGM tracks (`bgm/`), smoke-test samples (`samples/`), and base `pronunciation.json`.
- `02_scripts/` — Entrypoints (`run_pipeline.py`, `audition_voices.py`), modular Python stages (`src/`, including `tts_backends.py`, `tts_gpu_worker.py`, `make_contact_sheet.py`), and the Remotion studio (`remotion_studio/`).
- `03_docs/` — `director_workflow.md` (SOP), `README.md` (CLI docs), and `storyboard_schema.json`.
- `04_results/` — Per-paper working/output folders (`<slug>/output.mp4`, `paper_extracted.json`, `figures/`, `pages/`, `storyboard.json`, `audio/`, `timing.json`) and `voice_auditions/`.
- `05_admin/` — Exported `environment.yml` and `requirements.txt` for `paper2vid`, plus `environment_gpu_tts.yml` for the isolated `paper2vid-tts` GPU sidecar.

## Key Commands (`conda activate paper2vid`)
```bash
# 1. Extract text, raster figures (>= 400x300), and 120 DPI page previews
python 02_scripts/run_pipeline.py --pdf 01_data/pdfs/<paper>.pdf --paper-id <slug>

# 2. Crop a vector figure or subpanel at 300 DPI (normalized 0..1 bbox)
python 02_scripts/src/crop_figure.py --pdf 01_data/pdfs/<paper>.pdf --page <N> --bbox x0,y0,x1,y1 --dpi 300 --out 04_results/<slug>/figures/hero_01.png

# 3. Validate authored storyboard JSON against 03_docs/storyboard_schema.json
python 02_scripts/src/storyboard_schema.py --validate 04_results/<slug>/storyboard.json

# 4. Synthesize mastered audio (-16 LUFS; default kokoro 'af_heart:0.65,af_bella:0.35' / en-us, or GPU --tts-backend chatterbox 0.65/0.35), align captions, and render 1080p MP4
python 02_scripts/run_pipeline.py --paper-id <slug> --storyboard 04_results/<slug>/storyboard.json [--tts-backend kokoro|chatterbox] [--voice "af_heart:0.65,af_bella:0.35"] [--voice-ref 01_data/voices/ref.wav] [--bgm 01_data/bgm/dark_ambient_loop.mp3]

# 5. Generate 8-frame per-scene contact sheets & resolved beat-frame table for visual QA
python 02_scripts/src/make_contact_sheet.py --video 04_results/<slug>/output.mp4 --timing 04_results/<slug>/timing.json --out-dir 04_results/<slug>/contact_sheets --frames 8 --transitions

# Optional: preview Kokoro voices and weighted blends
python 02_scripts/audition_voices.py
```
