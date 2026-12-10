# Background Music Sources (`01_data/bgm/`)

## `dark_ambient_loop.mp3`
- **Track Name**: Dark Ambient Loop (`dark_ambient_loop.mp3`)
- **Origin / Source**: Procedurally generated locally with Python/NumPy + FFmpeg on 2026-12-10 (fallback used because `https://freepd.com/` returned `FreePD.com - Site Closed` and 404 on category pages `/electronic.php`, `/scoring.php`, `/misc.php`).
- **License**: CC0 1.0 / Public Domain (original deterministic procedural synthesis, no third-party samples or vocals).
- **Technical Spec**: `60.00 s` seamless loop, MP3 (`libmp3lame`), `192 kbps`, `48,000 Hz`, stereo (`1.37 MB`).
- **Musical / Spectral Design**: Slowly cross-fading D-minor pad progression (`Dm9 → Bbmaj9 → C6/9 → Am11`, all frequencies quantized to integer cycles over 60.0 s), soft D2 grounding drone, subtle muted fifth swell (1 cycle / 3.75 s, zero sharp percussion), circular FFT hall reverb (`3.8 s` darkened tail for click-free looping), high-pass at `32 Hz`, 2-pole low-pass at `2,200 Hz`, gentle `-3.5 dB` vocal-presence scoop centered at `1,350 Hz`, normalized to `-16 LUFS` / `-1.5 dBTP` prior to `-28 dB` pipeline ducking.
