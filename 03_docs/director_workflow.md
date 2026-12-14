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
### Voice Selection & TTS Backends
- **Fast CPU default (`kokoro`)**: Default voice is **`"af_heart:0.65,af_bella:0.35"`** (American English weighted blend, auto-selecting `en-us`). Language auto-switches to `en-us` for `af_`/`am_` primary voices and `en-gb` for `bf_`/`bm_`.
  - **Curated Kokoro voice shortlist:**
    - `af_heart` — warm, expressive US female narrator (`en-us`)
    - `af_bella` — bright, crisp US female narrator (`en-us`)
    - `af_heart:0.65,af_bella:0.35` *(default)* — balanced warm + articulate US female blend (`en-us`)
    - `am_fenrir:0.6,bm_george:0.4` — authoritative transatlantic male documentary blend (`en-us` auto; pass `--lang en-gb` if British phonetics are preferred)
- **Expressive local GPU backend (`chatterbox`, fallback `f5`)**: Pass `--tts-backend chatterbox` (or set `tts_backend` on the storyboard or individual scenes) to synthesize via the isolated `paper2vid-tts` sidecar environment on GPU (default preset: **`exaggeration=0.65`, `cfg_weight=0.35`** for lively, expressive YouTube-explainer delivery; lower to `0.40 / 0.55` for a calmer documentary pace; optional `voice_ref` points to a clean 10–15 s WAV inside `01_data/voices/`). The worker exits once synthesis completes so 100% of VRAM is freed before alignment and rendering.
- **Post-alignment transcript sanity check**: `generate_audio.py` runs a normalized word-level diff (`check_transcript_fidelity`) between canonical `scene.narration` and the Whisper transcript after alignment, ignoring stopwords, simple number-format forms, and UK/US `-ise`/`-ize` variants. Any substituted or omitted content word (e.g., `"endemic"` → `"dental"`, `"health"` → `"half"`) prints a `WARNING transcript diff` line with its approximate frame and is saved under each scene's `transcript_warnings` list in `timing.json`. Always inspect flagged words by ear before final render.
- Optional per-scene `tts_backend`, `voice`, `voice_ref`, `exaggeration`, `cfg_weight`, `speed`, and `lang` overrides are supported.

### Spoken-Beat Narration Rules (Anti-Robotic Prosody)
Follow these rules on **every** storyboard—they lift cadence on Kokoro and prevent drift or rushed phrasing on expressive GPU TTS:
- **Write for the ear, not an abstract:** Target **8–15 words per sentence**, with at most **one clause break** per sentence. Never stack three numbers or nested parentheticals in a single breath.
- **One claim or metric per beat:** Break dense findings into crisp rhythmic beats (e.g., *"By day ten, complete healing nearly doubled. Thirty-two percent with tetracycline—versus seventeen point six percent on placebo."*).
- **Use conversational signposts & micro-pauses:** Open transitions with natural human hooks (*"Here's the catch."*, *"So what changed?"*, *"Now look at the curve."*, *"One caveat matters here."*). Prefer full stops and em-dashes over semicolons.
- **Keep onscreen text crisp, spoken text smooth:** Display dense symbolic notation (`P = 0.028`, `≤ 7 cm²`, `95% CI 1.06–3.36`) in slide cards, captions, and callouts while keeping the spoken narration (paired with `pronunciation_map`) effortless to read aloud. On GPU neural TTS (e.g., Chatterbox), expand numeric decimals explicitly in `pronunciation_map` (e.g., `"17.6%": "seventeen point six percent"`, `"P = 0.028": "p equals zero point zero two eight"`, `"P < 0.001": "p less than zero point zero zero one"`) so decimal points or leading zeros are never misread, and prefer fluent 1–2 word respellings (avoid chopping Latin terms with 3+ hyphens, which creates syllable pauses).
- **Chunking guardrail for neural TTS:** Keep **every individual narration sentence under ~22 words** so GPU neural TTS maintains stable pitch, pacing, and clean sentence endings without drifting, speeding up, or hallucinating tail audio.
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
- During audio synthesis, replacements apply **only** to TTS input; `generate_audio.py` prompts `faster-whisper` with original spelling, collapses matched spoken expansions back into their canonical token in `timing.json` captions, and flags remaining content-word diffs via `check_transcript_fidelity`.
- For complex units or decimals where TTS cadence varies, inspect `timing.json` (and any `WARNING transcript diff` stderr output) after synthesis and add a `pronunciation_map` entry if needed.

---

## Motion Craft, Word-Exact Sync & Contact-Sheet QA

Adapted from [`promptosaur-motion`](https://github.com/maskaads/promptosaur-motion) for Remotion code-driven explainers:

1. **Order of work (audio-first, frame-locked):**
   1. Author the spoken-beat narration and initial `storyboard.json`, then validate it.
   2. Synthesize & align audio first (`generate_audio.py`) to produce `timing.json`, and resolve any `WARNING transcript diff` flags or misread decimals/numbers by ear.
   3. Inspect exact word start frames (`round(start_sec * fps)`) in `timing.json`—especially every spoken number, comparison, and pivot phrase.
   4. Bind visual beat triggers (`trigger_word` + optional 1-based `trigger_occurrence`) on bullets (`{"text": "...", "trigger_word": "..."}`), `metrics`, `shift_trigger_word` (`gap_split`), and `callout_trigger_word` (`figure_spotlight`), plus purposeful scene-level `transition` (`bloom_flash`, `zoom_push`, `slide_pan`, `cross_fade`) and `camera_motion` (`slow_push`, `drift_pan`, `focus_zoom`, `none`).
   5. Render (`--skip-audio`), generate labeled per-scene contact sheets, open and inspect every sheet, fix any missed cue, clipping, or overlap, and re-render (`--skip-audio`) before final audio/container verification.
2. **Motion discipline:**
   - **Fast ease-out, never linear:** Independent entrances use fast ease-out curves that settle smoothly (`easeOutExpo`, `easeOutCubic`, or restrained `easeOutBack` for metric pops). Slow constant camera drift is the only linear motion.
   - **Clamp every ease strictly to `[0, 1]`:** Helper functions in `02_scripts/remotion_studio/src/utils/beatSync.ts` return exact `0` at/before `startFrame` and exact `1` once settled so floating-point tails (e.g., `-4e-16`) never prematurely reveal hidden elements or jitter held text.
   - **Stagger independent entrances:** Never start two independent elements on the exact same frame—offset chrome/layers by 2–4 frames (e.g., kicker `f=0`, headline `f=3`, plate `f=6`; callout reticle `+0f`, dashed leader `+2f`, `KEY INSIGHT` pill `+4f`).
   - **Hold settled text completely still:** Reserve final CSS grid/flex slots so newly entering cards never reflow already-visible cards; hold text completely still for at least **12–15 frames** after landing (aim for ~1 s reading time per 3 words), and halt final-scene camera motion for the last **15 frames** so the outro ends clean and rock-steady.
   - **Continuous visual momentum:** Change something meaningful on screen every **2–4 seconds** (ideally 1.5–2.5 s across major reveals, synced highlight pills, focus-zooms, or cuts)—never leave a 15-second static slide.
   - **Non-black opening thumbnail:** Frame 0 of Scene 1 (`title_card`) starts immediately opaque and legible since video players commonly grab frame 0 as the thumbnail.
3. **Word-exact sync rule:**
   - Every visual reveal (SOTA card, `gap_split` pane/item/arrow, `figure_spotlight` sidebar card, callout reticle/pill + targeted focus-zoom, `key_metrics` card slam + numeric count-up, `outro` takeaway row) triggers on the **exact first frame of its anchor word** from `timing.json` (`beatSync.ts`). A frame early reads as in sync; a frame late reads as lagging.
   - All `bullets` still accept plain strings for 100% backward compatibility (falling back gracefully to staggered entrances when `trigger_word` is omitted).
   - Keep `BloomFlashOverlay` layered beneath `ChromeOverlay` (`zIndex: 30`) and `CaptionBar` (`zIndex: 40`) so luminance cuts never wash out captions.
4. **Encoded-file audio headroom:**
   - AAC encoding can bump true peak by ~1.5 dB over the dry WAV, so always measure integrated loudness (`ebur128`) and true peak directly on the rendered **MP4**, not only on `narration.wav`.
5. **Contact-sheet QA (`make_contact_sheet.py`):**
   - Never rely solely on a single midpoint screenshot. Generate an **8-frame (`2×4`) or 6-frame (`2×3`) labeled contact sheet per scene** (sampling entrance/frame 0, pre-beat confirmation, every `trigger_frame + 10`, midpoint, and settled pre-exit) plus `--transitions` cut checks:
     ```bash
     python 02_scripts/src/make_contact_sheet.py \
       --video 04_results/<slug>/output.mp4 \
       --timing 04_results/<slug>/timing.json \
       --out-dir 04_results/<slug>/contact_sheets \
       --frames 8 \
       --transitions
     ```
   - Review the printed **Resolved Beat-Frame Table** (`Missed explicit triggers: 0`, zero flagged `EMPTY`/`DARK`/`BURNED` tiles) and open every `sheet_*.png` visually.

---

## Step 4 — Validate, Audio-Align, Bind Beats, Render & Contact-Sheet QA

1. **Validate schema**:
   ```bash
   python 02_scripts/src/storyboard_schema.py --validate 04_results/<slug>/storyboard.json
   ```
2. **Synthesize audio & align words first** (includes `-16 LUFS` / `-1.5 dBTP` two-pass `loudnorm` and `check_transcript_fidelity`):
   ```bash
   python 02_scripts/src/generate_audio.py \
     --storyboard 04_results/<slug>/storyboard.json \
     --output-dir 04_results/<slug> \
     [--tts-backend chatterbox --exaggeration 0.65 --cfg-weight 0.35]
   ```
   Check stderr for any `WARNING transcript diff` entries, confirm total duration (aim for 120–160 s) and canonical spelling in `timing.json`, and note exact word `start_frame` offsets for every card, number, pivot, and figure callout.
3. **Bind beat triggers & render 1080p/30fps MP4** (pass `--skip-audio` to reuse `narration.wav` and `timing.json`, or run end-to-end without Step 2 on quick drafts):
   ```bash
   python 02_scripts/run_pipeline.py \
     --paper-id <slug> \
     --storyboard 04_results/<slug>/storyboard.json \
     [--bgm 01_data/bgm/dark_ambient_loop.mp3] \
     --skip-audio
   ```
   *(Subtle 48 kHz stereo micro-SFX—`bloom_riser.wav`, `transition_whoosh.wav`, `card_tick.wav`, `callout_lock.wav`, `metric_pop.wav`—fire automatically on resolved beat frames; pass `--no-sfx` to mute them.)*
4. **Run contact-sheet QA** (`02_scripts/src/make_contact_sheet.py --video ... --timing ... --out-dir ... --frames 8 --transitions`) and visually inspect every sheet PNG:
   - Frame 0 thumbnail is crisp and immediately populated.
   - Beat-synced cards, metrics, and figure callouts start **hidden** before their anchor word and appear on the exact `trigger_word` frame (cleanly landed by `+10f`).
   - Transitions (especially `bloom_flash`) bridge cuts cleanly without washing out the caption bar.
   - Zero headline, card, figure caption, or footnote collisions with the bottom-third caption bar; no clipped figure axis labels/rows under `focus_zoom`.
   - Zero `Missed explicit triggers` and clean encoded MP4 loudness via `ffmpeg ... -af ebur128=peak=true`.
5. **Fix and re-render** if any check fails (`--skip-audio` for visual/trigger-only fixes), then report the final `04_results/<slug>/output.mp4` path, contact sheet folder, resolved beat-frame table, duration, voice preset, and loudness summary.
