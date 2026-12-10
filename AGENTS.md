# paper2vid — Antigravity Agent Instructions

This repository converts scientific manuscript PDFs into 2–3 minute 1080p/30fps dark-mode motion-graphics explainer videos locally (PyMuPDF + Kokoro-82M ONNX + `faster-whisper` + Remotion).

**When the user asks to "turn `<paper.pdf>` into a video"**, act directly as the Director and follow the full SOP in [03_docs/director_workflow.md](03_docs/director_workflow.md) (do **not** use Ollama unless the user explicitly asks for it).

## Repository Layout
- `01_data/` — Input PDFs (`pdfs/`), Kokoro ONNX models (`models/kokoro/`), procedural UI SFX (`sfx/`), optional BGM tracks (`bgm/`), smoke-test samples (`samples/`), and base `pronunciation.json`.
- `02_scripts/` — Entrypoints (`run_pipeline.py`, `audition_voices.py`), modular Python stages (`src/`), and the Remotion studio (`remotion_studio/`).
- `03_docs/` — `director_workflow.md` (SOP), `README.md` (CLI docs), and `storyboard_schema.json`.
- `04_results/` — Per-paper working/output folders (`<slug>/output.mp4`, `paper_extracted.json`, `figures/`, `pages/`, `storyboard.json`, `audio/`, `timing.json`) and `voice_auditions/`.
- `05_admin/` — Exported `environment.yml` and `requirements.txt` for the `paper2vid` conda environment.

## Key Commands (`conda activate paper2vid`)
```bash
# 1. Extract text, raster figures (>= 400x300), and 120 DPI page previews
python 02_scripts/run_pipeline.py --pdf 01_data/pdfs/<paper>.pdf --paper-id <slug>

# 2. Crop a vector figure or subpanel at 300 DPI (normalized 0..1 bbox)
python 02_scripts/src/crop_figure.py --pdf 01_data/pdfs/<paper>.pdf --page <N> --bbox x0,y0,x1,y1 --dpi 300 --out 04_results/<slug>/figures/hero_01.png

# 3. Validate authored storyboard JSON against 03_docs/storyboard_schema.json
python 02_scripts/src/storyboard_schema.py --validate 04_results/<slug>/storyboard.json

# 4. Synthesize mastered audio (-16 LUFS, default bm_daniel / en-gb), align captions, and render 1080p MP4
python 02_scripts/run_pipeline.py --paper-id <slug> --storyboard 04_results/<slug>/storyboard.json [--voice "bm_daniel"] [--bgm 01_data/bgm/dark_ambient_loop.mp3]

# Optional: preview Kokoro voices and weighted blends
python 02_scripts/audition_voices.py
```
