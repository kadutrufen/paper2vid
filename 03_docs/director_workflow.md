# AGY-Native Director Workflow (SOP)

Use this procedure whenever the user requests: **"turn `<paper.pdf>` into a video"** (using the active LLM agent directly for scripting, visual inspection, cropping, and QA rather than Ollama).

Use the `paper2vid` conda environment (`conda activate paper2vid`).

---

## Step 1 — Extract Manuscript Text, Figures & Page Thumbnails

Place or reference the PDF (typically under `01_data/pdfs/`) and choose a concise lowercase slug `<slug>` (e.g., `vaswani2017_attention`):

```bash
python 02_scripts/run_pipeline.py --pdf <paper.pdf> --paper-id <slug>
```

Outputs created under `04_results/<slug>/`:
- `paper_extracted.json` — detected title, header authors, year, abstract, ordered sections (`is_references` flagged), raster figure metadata with nearest captions, and rendered page preview index.
- `figures/` — deduplicated embedded raster images `>= 400×300` px (CMYK/alpha converted cleanly to RGB PNG).
- `pages/` — 120 DPI PNG thumbnails (`page_01.png`, `page_02.png`, ...) exposing vector-only plots and multi-panel LaTeX diagrams that raster extraction skips.

Pass `--extract-tables` if key benchmark metrics live inside complex PDF tables.

---

## Step 2 — Read Content & Inspect / Crop Hero Figures

1. Read `04_results/<slug>/paper_extracted.json` thoroughly (abstract, intro/related work, method, quantitative results, limitations/conclusion). Ground **every** statistic, baseline, sample size, p-value, and mechanism strictly in the manuscript.
2. Visually inspect candidate images inside `04_results/<slug>/figures/` and the relevant thumbnail pages listed with `captions_detected` in `04_results/<slug>/pages/`.
3. If the best overview diagram or results chart is vector-drawn (absent from `figures/`) or cramped inside a dense multi-panel figure, crop 1–2 hero plates at **300 DPI** using normalized `[0..1]` page coordinates (`x0,y0,x1,y1`, origin at top-left):

```bash
python 02_scripts/src/crop_figure.py \
  --pdf <paper.pdf> \
  --page <1-based-page> \
  --bbox x0,y0,x1,y1 \
  --dpi 300 \
  --out 04_results/<slug>/figures/hero_fig1.png
```

4. Re-open each cropped PNG to verify tight, legible margins with no clipped axis labels or stray paragraph text. If cropped labels are close to the edge, adjust `--bbox` or add `--pad 0.01`.

---

## Step 3 — Author `04_results/<slug>/storyboard.json`

Write `04_results/<slug>/storyboard.json` conforming strictly to [storyboard_schema.json](storyboard_schema.json).

### Pacing & Tone Targets
- **Length**: **320–420 spoken words** total (~2.0 to 2.5 minutes at Kokoro documentary cadence with `speed` around `1.04–1.08`).
- **Voice style**: Crisp, analytical, high-signal explainer prose in the cadence of *AI Revolution* and *Promptosaur* — short declarative sentences, clear causal pivots, zero filler hype.
- **Voice selection**: Default voice is **`"bm_daniel"`** (British English, auto-selecting `en-gb`). Set top-level `voice` to `"bm_daniel"` unless the user requests another Kokoro voice ID or weighted blend (e.g., `"af_heart"`, `"bm_george"`, `"af_heart:0.65,af_bella:0.35"`, `"am_fenrir:0.6,bm_george:0.4"`). Language auto-switches to `en-gb` for `bf_`/`bm_` primary voices and `en-us` for `af_`/`am_`. Optional per-scene `voice`, `speed`, and `lang` overrides are supported.
- **Accent color**: Pick a high-contrast `accent_color` (`#RRGGBB`) fitting the paper domain (e.g., `#38BDF8` sky cyan for ML/systems, `#34D399` emerald for biology/genomics, `#F59E0B` amber for physics/materials, `#F472B6` magenta-rose for chemistry/imaging) plus a complementary `secondary_color`.

### Recommended 6–8 Scene Arc
| # | Template | Role | Layout Tips |
| --- | --- | --- | --- |
| 1 | `title_card` | Sharp 1–2 sentence hook stating why the paper matters | Headline ≤ 80 chars, 2–3 brief overview tags in `bullets`, `venue` + `year`. |
| 2 | `sota_cards` | Today's prior state of the art | Exactly **3** `bullets` formatted as `"Short Label: concise detail"`. |
| 3 | `gap_split` | Exact bottleneck vs. this paper's breakthrough | **4** `bullets` formatted as `"Label: detail"` — first 2 render left (Limitation / Status Quo), last 2 render right (This Paper's Shift). |
| 4–5 | `figure_spotlight` | 1–2 scenes walking through method diagram & hero result chart | Reference relative path `figures/<name>.png`, add concise `figure_caption`, 2–3 sidebar `bullets`, a crisp `callout` insight, and a visually verified `callout_point: [x, y]` anchored to the **border or whitespace** beside the highlighted feature (never covering figure text). |
| 6 | `key_metrics` | Headline quantitative findings | **3–4** `metrics` entries (`label`, numeric `value` like `"94.2%"` or `"3.8x"` for animated count-up, comparison `delta`, concise `context` noting baseline/units). |
| 7 | `outro` | Big-picture takeaway, caveat/next step, and source citation | 2–3 crisp takeaway `bullets`; citation plaque populates automatically from `title`, `authors_short`, `year`, `venue`. |

### Scientific Spelling & `pronunciation_map`
- Keep **exact scientific spelling** inside `narration` and `highlight_terms` (`SOTA`, `mRNA`, `RNA-seq`, `p < 0.001`, model/gene acronyms, hyphenated terms).
- Common entries live in [01_data/pronunciation.json](../01_data/pronunciation.json). Add **paper-specific** terms (method names, gene symbols, reagent codes, author names) to `storyboard.pronunciation_map`.
- During audio synthesis, replacements apply **only** to Kokoro TTS input; `generate_audio.py` prompts `faster-whisper` with original spelling and collapses matched spoken expansions back into their canonical token in `timing.json` captions.
- For complex units or decimals where TTS cadence varies, inspect `timing.json` after synthesis and add a `pronunciation_map` entry if needed.

---

## Step 4 — Validate, Render & Visually Verify

1. **Validate schema**:
   ```bash
   python 02_scripts/src/storyboard_schema.py --validate 04_results/<slug>/storyboard.json
   ```
2. **Render final 1080p/30fps MP4** (includes `-16 LUFS` / `-1.5 dBTP` two-pass `loudnorm`, subtle UI transition/metric SFX, and optional `--bgm` ducked to `-28 dB`):
   ```bash
   python 02_scripts/run_pipeline.py \
     --paper-id <slug> \
     --storyboard 04_results/<slug>/storyboard.json \
     [--voice "<voice-or-blend>"] \
     [--bgm 01_data/bgm/<track>.mp3]
   ```
   *(If you later tweak only visuals, `callout_point`, colors, or `highlight_terms` without changing narration, add `--skip-audio` to reuse `narration.wav` and `timing.json`.)*
3. **Inspect `timing.json`**: Check total duration (aim for 120–180s), verify no garbled scientific terms in aligned captions, and double-check that every scene has contiguous frames.
4. **Extract 1 preview frame near the midpoint of every scene** (compute midpoints from `timing.json`'s `start_sec` and `end_sec`) using `ffmpeg -ss <sec> -i 04_results/<slug>/output.mp4 -frames:v 1 ...` into scratch space and visually read every PNG.
5. **Visual QA checklist**:
   - No headline, card, figure caption, or footnote collides with the bottom-third caption bar.
   - Cropped figures are sharp, unclipped, and legible.
   - `figure_spotlight` `callout_point` beacons and dashed leader lines target the right feature without obscuring labels.
   - `highlight_terms` pills highlight cleanly without broken wrapping.
   - Captions display exact scientific spelling with no awkward orphan words.
6. **Fix and re-render** if any check fails (`--skip-audio` for visual-only fixes), then report the final `04_results/<slug>/output.mp4` path, duration, voice used, loudness summary, and any caveats.
