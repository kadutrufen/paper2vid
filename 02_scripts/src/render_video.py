#!/usr/bin/env python3
"""Stage 5: Stage local narration (with optional ducked BGM), SFX, and figures, then render MP4 via Remotion."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import DATA_DIR, DEFAULT_BGM_DUCK_DB, DEFAULT_SAMPLES_DIR, DEFAULT_SFX_DIR, PROJECT_ROOT, REMOTION_DIR
from src.generate_audio import mix_bgm
from src.storyboard_schema import load_storyboard


def _stage_file(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists():
        dst.unlink()
    try:
        os.link(src, dst)
    except OSError:
        shutil.copy2(src, dst)


def _resolve_asset(raw_path: str, search_roots: list[Path]) -> Path:
    candidate = Path(raw_path).expanduser()
    if candidate.is_absolute():
        if candidate.is_file():
            return candidate
        raise FileNotFoundError(f"Asset file not found: {candidate}")
    for root in search_roots:
        joined = (root / candidate).resolve()
        if joined.is_file():
            return joined
    searched = ", ".join(str(r) for r in search_roots)
    raise FileNotFoundError(f"Could not find asset '{raw_path}'. Searched: {searched}")


def render_video(
    storyboard_path: Path,
    timing_path: Path,
    output_mp4: Path,
    remotion_dir: Path = REMOTION_DIR,
    sfx_dir: Path = DEFAULT_SFX_DIR,
    enable_sfx: bool = True,
    bgm_path: Path | None = None,
    bgm_duck_db: float = DEFAULT_BGM_DUCK_DB,
    composition_id: str = "PaperExplainer",
    crf: int = 18,
    concurrency: int | None = None,
    gl: str = "angle",
) -> tuple[Path, float]:
    """Render synced 1080p/30fps H.264 explainer MP4 using Remotion headless Chrome."""
    storyboard_path = storyboard_path.expanduser().resolve()
    timing_path = timing_path.expanduser().resolve()
    output_mp4 = output_mp4.expanduser().resolve()
    remotion_dir = remotion_dir.expanduser().resolve()

    if not (remotion_dir / "node_modules").is_dir():
        raise RuntimeError(
            f"Remotion dependencies not installed in {remotion_dir}. Run `npm install` inside 02_scripts/remotion_studio/."
        )

    storyboard = load_storyboard(storyboard_path)
    timing: dict[str, Any] = json.loads(timing_path.read_text(encoding="utf-8"))
    paper_dir = timing_path.parent
    search_roots = [paper_dir, storyboard_path.parent, PROJECT_ROOT, DATA_DIR, DEFAULT_SAMPLES_DIR]

    audio_src = _resolve_asset(timing["audio_file"], [paper_dir, PROJECT_ROOT])
    if bgm_path is not None:
        resolved_bgm = _resolve_asset(str(bgm_path), [PROJECT_ROOT, DATA_DIR / "bgm", paper_dir])
        mixed_audio = paper_dir / "audio" / "narration_with_bgm.wav"
        print(f"[render_video] Mixing BGM {resolved_bgm.name} ducked to {bgm_duck_db:.1f} dB -> {mixed_audio}")
        audio_src = mix_bgm(narration_wav=audio_src, bgm_path=resolved_bgm, out_wav=mixed_audio, duck_db=bgm_duck_db)

    job_id = f"{paper_dir.name}_{os.getpid()}"
    public_rel_root = Path("_render_jobs") / job_id
    staging_dir = remotion_dir / "public" / public_rel_root
    staging_dir.mkdir(parents=True, exist_ok=True)

    env = os.environ.copy()
    py_bin = str(Path(sys.executable).resolve().parent)
    env["PATH"] = f"{py_bin}:{env.get('PATH', '')}"

    npx_exe = shutil.which("npx", path=env["PATH"])
    if not npx_exe:
        raise RuntimeError("Could not locate `npx` on PATH. Activate the `paper2vid` conda environment.")

    try:
        audio_dst = staging_dir / audio_src.name
        _stage_file(audio_src, audio_dst)
        audio_public_path = (public_rel_root / audio_src.name).as_posix()

        sfx_manifest = (
            ("transition", "transition_whoosh.wav"),
            ("metricPop", "metric_pop.wav"),
            ("bloomRiser", "bloom_riser.wav"),
            ("cardTick", "card_tick.wav"),
            ("calloutLock", "callout_lock.wav"),
        )
        sfx_props: dict[str, str | None] = {key: None for key, _ in sfx_manifest}
        if enable_sfx and sfx_dir.is_dir():
            for prop_key, filename in sfx_manifest:
                sfx_file = sfx_dir / filename
                if sfx_file.is_file():
                    _stage_file(sfx_file, staging_dir / "sfx" / filename)
                    sfx_props[prop_key] = (public_rel_root / "sfx" / filename).as_posix()

        resolved_storyboard = storyboard.model_dump()
        for idx, scene in enumerate(resolved_storyboard["scenes"]):
            fig_raw = scene.get("figure_path")
            if fig_raw:
                fig_src = _resolve_asset(fig_raw, search_roots)
                fig_name = f"fig_{idx:02d}_{fig_src.name}"
                _stage_file(fig_src, staging_dir / "figures" / fig_name)
                scene["figure_path"] = (public_rel_root / "figures" / fig_name).as_posix()

        props_payload = {
            "storyboard": resolved_storyboard,
            "timing": timing,
            "audioSrc": audio_public_path,
            "sfx": sfx_props,
        }
        props_path = paper_dir / "render_props.json"
        props_path.write_text(json.dumps(props_payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

        output_mp4.parent.mkdir(parents=True, exist_ok=True)
        cmd = [
            npx_exe,
            "remotion",
            "render",
            "src/index.ts",
            composition_id,
            str(output_mp4),
            f"--props={props_path}",
            "--codec=h264",
            "--pixel-format=yuv420p",
            "--audio-codec=aac",
            f"--crf={crf}",
            "--overwrite",
        ]
        if gl:
            cmd.append(f"--gl={gl}")
        if concurrency is not None:
            cmd.append(f"--concurrency={concurrency}")

        print(f"[render_video] Rendering {timing['total_frames']} frames @ {timing['fps']} fps -> {output_mp4}")
        t0 = time.perf_counter()
        subprocess.run(cmd, cwd=str(remotion_dir), env=env, check=True)
        elapsed = time.perf_counter() - t0
    finally:
        shutil.rmtree(staging_dir, ignore_errors=True)
        jobs_parent = remotion_dir / "public" / "_render_jobs"
        if jobs_parent.is_dir() and not any(jobs_parent.iterdir()):
            jobs_parent.rmdir()

    if not output_mp4.is_file() or output_mp4.stat().st_size == 0:
        raise RuntimeError(f"Remotion completed without producing a valid file at {output_mp4}")

    print(f"[render_video] Done in {elapsed:.2f}s ({output_mp4.stat().st_size / (1024 * 1024):.2f} MB)")
    return output_mp4, elapsed


def main() -> None:
    parser = argparse.ArgumentParser(description="Render final 1080p MP4 video using Remotion CLI.")
    parser.add_argument("--storyboard", required=True, type=Path, help="Path to storyboard.json.")
    parser.add_argument("--timing", required=True, type=Path, help="Path to timing.json from generate_audio.py.")
    parser.add_argument("--output", required=True, type=Path, help="Destination MP4 file path.")
    parser.add_argument("--remotion-dir", default=REMOTION_DIR, type=Path, help="Path to remotion_studio project.")
    parser.add_argument("--sfx-dir", default=DEFAULT_SFX_DIR, type=Path, help="Directory with procedural UI SFX WAVs.")
    parser.add_argument("--no-sfx", action="store_true", help="Disable procedural transition, card, callout, and metric SFX.")
    parser.add_argument("--bgm", default=None, type=Path, help="Optional background music track (MP3/WAV/etc.).")
    parser.add_argument(
        "--bgm-duck-db",
        default=DEFAULT_BGM_DUCK_DB,
        type=float,
        help="BGM attenuation below narration level in dB (default: -28.0).",
    )
    parser.add_argument("--crf", default=18, type=int, help="H.264 CRF quality (lower is sharper, default: 18).")
    parser.add_argument("--concurrency", default=None, type=int, help="Remotion browser render concurrency.")
    parser.add_argument("--gl", default="angle", help="Remotion WebGL backend (angle, swiftshader, egl, vulkan).")
    args = parser.parse_args()

    render_video(
        storyboard_path=args.storyboard,
        timing_path=args.timing,
        output_mp4=args.output,
        remotion_dir=args.remotion_dir,
        sfx_dir=args.sfx_dir,
        enable_sfx=not args.no_sfx,
        bgm_path=args.bgm,
        bgm_duck_db=args.bgm_duck_db,
        crf=args.crf,
        concurrency=args.concurrency,
        gl=args.gl,
    )


if __name__ == "__main__":
    main()
