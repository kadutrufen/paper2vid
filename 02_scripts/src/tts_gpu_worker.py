#!/usr/bin/env python3
"""Isolated GPU TTS batch worker executed inside the dedicated `paper2vid-tts` environment.

Loads the neural TTS model once per invocation for all requested chunks and exits immediately
afterward so 100% of GPU VRAM is released back to the OS prior to alignment and video rendering.
Supports `chatterbox` (primary, with two-phase batched CUDA bfloat16 staging to fit inside ~1.3 GB
VRAM on shared 8 GB GPUs) and optional `f5` fallback.
"""

from __future__ import annotations

import argparse
import copy
import json
import sys
import time
import warnings
from pathlib import Path
from typing import Any

import numpy as np
import soundfile as sf
import torch
import torch.nn.functional as F

warnings.filterwarnings("ignore", category=FutureWarning, module=r"diffusers|contextlib")
warnings.filterwarnings("ignore", message="pkg_resources is deprecated", category=UserWarning)


def _set_seed(seed: int) -> None:
    torch.manual_seed(seed)
    np.random.seed(seed % (2**32 - 1))
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)


def _clean_edges_and_tail(
    wav: np.ndarray,
    sr: int,
    rms_thresh: float = 0.008,
    min_gap_sec: float = 0.55,
    max_blip_sec: float = 0.38,
    pad_sec: float = 0.045,
    fade_sec: float = 0.018,
) -> np.ndarray:
    """Trim leading/trailing silence, drop tiny detached tail artifacts, and apply click-free fades."""
    arr = np.asarray(wav, dtype=np.float32).reshape(-1)
    if arr.size == 0 or not np.isfinite(arr).all():
        arr = np.nan_to_num(arr, nan=0.0, posinf=0.0, neginf=0.0)
    if arr.size < int(sr * 0.08):
        return arr

    hop = max(1, int(sr * 0.01))
    n_frames = arr.size // hop
    if n_frames == 0:
        return arr
    frames = arr[: n_frames * hop].reshape(n_frames, hop)
    env = np.sqrt(np.mean(np.square(frames), axis=1))
    peak_env = float(np.max(env))
    if peak_env < 1e-5:
        return arr
    thresh = max(rms_thresh, peak_env * 0.025)
    active = env > thresh

    # Find contiguous voiced islands (start_frame, end_frame exclusive)
    islands: list[tuple[int, int]] = []
    start = None
    for idx, flag in enumerate(active):
        if flag and start is None:
            start = idx
        elif not flag and start is not None:
            islands.append((start, idx))
            start = None
    if start is not None:
        islands.append((start, n_frames))

    if not islands:
        return arr

    # Strip short detached low-energy trailing bursts caused by neural EOS noise
    while len(islands) >= 2:
        prev_s, prev_e = islands[-2]
        last_s, last_e = islands[-1]
        gap_s = (last_s - prev_e) * (hop / float(sr))
        blip_s = (last_e - last_s) * (hop / float(sr))
        blip_peak = float(np.max(env[last_s:last_e]))
        if gap_s >= min_gap_sec and blip_s <= max_blip_sec and blip_peak <= peak_env * 0.55:
            islands.pop()
        else:
            break

    pad = int(round(pad_sec * sr))
    s_idx = max(0, islands[0][0] * hop - pad)
    e_idx = min(arr.size, islands[-1][1] * hop + pad)
    clipped = arr[s_idx:e_idx].copy()

    fade_n = min(int(round(fade_sec * sr)), clipped.size // 4)
    if fade_n > 1:
        clipped[:fade_n] *= np.linspace(0.0, 1.0, fade_n, dtype=np.float32)
        clipped[-fade_n:] *= np.linspace(1.0, 0.0, fade_n, dtype=np.float32)

    peak = float(np.max(np.abs(clipped)))
    if peak > 0.96:
        clipped *= 0.96 / peak
    return clipped


def _resolve_device(requested: str) -> str:
    if requested == "cpu":
        return "cpu"
    if torch.cuda.is_available():
        return "cuda"
    if requested == "cuda":
        raise RuntimeError("CUDA requested for GPU TTS worker, but torch.cuda.is_available() is False.")
    return "cpu"


def _run_chatterbox(jobs: list[dict[str, Any]], device: str) -> dict[str, Any]:
    from chatterbox.tts import ChatterboxTTS, T3Cond, drop_invalid_tokens, punc_norm

    t_start = time.perf_counter()
    free_gb = 0.0
    total_gb = 0.0
    if device == "cuda":
        free_b, total_b = torch.cuda.mem_get_info()
        free_gb = free_b / 1e9
        total_gb = total_b / 1e9
        # Smoke-check Blackwell/CUDA tensor execution explicitly before loading checkpoints
        _probe = torch.randn(16, device="cuda")
        _ = float((_probe @ _probe).item())
        del _probe

    t_load = time.perf_counter()
    model = ChatterboxTTS.from_pretrained(device="cpu")
    sr = int(model.sr)
    load_sec = time.perf_counter() - t_load
    builtin_conds = copy.deepcopy(model.conds)

    # Prepare and cache voice conditionals on CPU (fast and zero VRAM overhead)
    t3_cond_cache: dict[tuple[str, float], T3Cond] = {}
    gen_cond_cache: dict[str, dict[str, Any]] = {}

    prepared: list[dict[str, Any]] = []
    for idx, job in enumerate(jobs):
        voice_ref = job.get("voice_ref")
        ref_key = str(Path(voice_ref).resolve()) if voice_ref else "__builtin__"
        exaggeration = float(job.get("exaggeration", 0.65))
        cfg_weight = float(job.get("cfg_weight", 0.35))
        temperature = float(job.get("temperature", 0.78))
        repetition_penalty = float(job.get("repetition_penalty", 1.2))
        ex_key = (ref_key, round(exaggeration, 4))

        if ex_key not in t3_cond_cache:
            if voice_ref:
                ref_path = Path(voice_ref).expanduser().resolve()
                if not ref_path.is_file():
                    raise FileNotFoundError(f"Voice reference WAV not found: {ref_path}")
                model.prepare_conditionals(str(ref_path), exaggeration=exaggeration)
                src_conds = model.conds
            else:
                if builtin_conds is None:
                    raise RuntimeError("Chatterbox built-in conditionals missing; pass --voice-ref <wav>.")
                src_conds = builtin_conds
            base_t3 = src_conds.t3
            t3_cond_cache[ex_key] = T3Cond(
                speaker_emb=base_t3.speaker_emb.detach().cpu().clone(),
                cond_prompt_speech_tokens=(
                    base_t3.cond_prompt_speech_tokens.detach().cpu().clone()
                    if base_t3.cond_prompt_speech_tokens is not None
                    else None
                ),
                emotion_adv=exaggeration * torch.ones(1, 1, 1, dtype=torch.float32),
            )
            if ref_key not in gen_cond_cache:
                gen_cond_cache[ref_key] = {
                    k: (v.detach().cpu().clone() if torch.is_tensor(v) else copy.deepcopy(v))
                    for k, v in src_conds.gen.items()
                }

        norm_text = punc_norm(str(job["text"]).strip())
        text_tokens = model.tokenizer.text_to_tokens(norm_text)
        if cfg_weight > 0.0:
            text_tokens = torch.cat([text_tokens, text_tokens], dim=0)
        text_tokens = F.pad(text_tokens, (1, 0), value=model.t3.hp.start_text_token)
        text_tokens = F.pad(text_tokens, (0, 1), value=model.t3.hp.stop_text_token)

        n_words = max(1, len(norm_text.split()))
        # Generous ceiling (~25 Hz speech tokens => ~40 tokens/word cap) preventing runaway EOS loops
        max_new_tokens = int(job.get("max_new_tokens") or min(900, max(160, n_words * 32)))
        prepared.append(
            {
                "job": job,
                "index": idx,
                "ex_key": ex_key,
                "ref_key": ref_key,
                "text": norm_text,
                "text_tokens": text_tokens,
                "cfg_weight": cfg_weight,
                "temperature": temperature,
                "repetition_penalty": repetition_penalty,
                "max_new_tokens": max_new_tokens,
                "seed": int(job.get("seed", 42 + idx)),
            }
        )

    peak_vram_p1 = 0.0
    peak_vram_p2 = 0.0
    use_bf16 = device == "cuda" and torch.cuda.is_bf16_supported()
    mode = "cpu_fp32"
    if device == "cuda":
        mode = "batched_staged_bf16" if use_bf16 else "batched_staged_fp32"

    # Phase 1: Batch-generate discrete speech tokens with T3
    t_p1 = time.perf_counter()
    t3_dtype = torch.bfloat16 if use_bf16 else torch.float32
    if device == "cuda":
        torch.cuda.reset_peak_memory_stats()
    model.t3.to(device=device, dtype=t3_dtype).eval()

    t3_cond_dev_cache: dict[tuple[str, float], T3Cond] = {}
    for ex_key, cpu_cond in t3_cond_cache.items():
        c_dev = copy.deepcopy(cpu_cond).to(device=device)
        if c_dev.speaker_emb is not None:
            c_dev.speaker_emb = c_dev.speaker_emb.to(t3_dtype)
        if c_dev.emotion_adv is not None:
            c_dev.emotion_adv = c_dev.emotion_adv.to(t3_dtype)
        t3_cond_dev_cache[ex_key] = c_dev

    token_outputs: list[tuple[torch.Tensor, float]] = []
    for item in prepared:
        _set_seed(item["seed"])
        tc0 = time.perf_counter()
        if device == "cuda" and use_bf16:
            ctx = torch.amp.autocast("cuda", dtype=torch.bfloat16)
        else:
            from contextlib import nullcontext

            ctx = nullcontext()
        with torch.inference_mode(), ctx:
            speech_tokens = model.t3.inference(
                t3_cond=t3_cond_dev_cache[item["ex_key"]],
                text_tokens=item["text_tokens"].to(device),
                max_new_tokens=item["max_new_tokens"],
                temperature=item["temperature"],
                cfg_weight=item["cfg_weight"],
                repetition_penalty=item["repetition_penalty"],
            )
        speech_tokens = drop_invalid_tokens(speech_tokens[0])
        speech_tokens = speech_tokens[speech_tokens < 6561].detach().cpu()
        token_outputs.append((speech_tokens, time.perf_counter() - tc0))

    if device == "cuda":
        peak_vram_p1 = torch.cuda.max_memory_allocated() / 1e9
    model.t3.to("cpu")
    t3_cond_dev_cache.clear()
    if device == "cuda":
        torch.cuda.empty_cache()
    phase1_sec = time.perf_counter() - t_p1

    # Phase 2: Batch-decode waveforms with S3Gen (full fp32 for crisp audio fidelity; ~1.2 GB VRAM)
    t_p2 = time.perf_counter()
    if device == "cuda":
        torch.cuda.reset_peak_memory_stats()
    model.s3gen.to(device=device).eval()
    gen_dev_cache = {
        ref_key: {k: (v.to(device) if torch.is_tensor(v) else v) for k, v in ref_dict.items()}
        for ref_key, ref_dict in gen_cond_cache.items()
    }

    job_results: list[dict[str, Any]] = []
    for item, (speech_tokens, t3_sec) in zip(prepared, token_outputs):
        tw0 = time.perf_counter()
        _set_seed(item["seed"])
        if speech_tokens.numel() == 0:
            wav_np = np.zeros(int(sr * 0.2), dtype=np.float32)
        else:
            with torch.inference_mode():
                wav, _ = model.s3gen.inference(
                    speech_tokens=speech_tokens.to(device),
                    ref_dict=gen_dev_cache[item["ref_key"]],
                )
            wav_np = wav.squeeze(0).float().detach().cpu().numpy()
            if model.watermarker is not None:
                wav_np = model.watermarker.apply_watermark(wav_np, sample_rate=sr)
            wav_np = _clean_edges_and_tail(wav_np, sr=sr)

        out_path = Path(item["job"]["out_wav"]).expanduser().resolve()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        sf.write(str(out_path), wav_np, sr, subtype="PCM_16")
        s3_sec = time.perf_counter() - tw0
        dur = float(wav_np.size) / float(sr)
        n_words = max(1, len(item["text"].split()))
        job_results.append(
            {
                "id": item["job"]["id"],
                "out_wav": str(out_path),
                "sample_rate": sr,
                "duration_sec": round(dur, 4),
                "num_tokens": int(speech_tokens.numel()),
                "word_count": n_words,
                "wpm": round((n_words / max(0.05, dur)) * 60.0, 1),
                "t3_elapsed_sec": round(t3_sec, 3),
                "s3gen_elapsed_sec": round(s3_sec, 3),
            }
        )

    if device == "cuda":
        peak_vram_p2 = torch.cuda.max_memory_allocated() / 1e9
    model.s3gen.to("cpu")
    gen_dev_cache.clear()
    if device == "cuda":
        torch.cuda.empty_cache()
    phase2_sec = time.perf_counter() - t_p2

    return {
        "backend": "chatterbox",
        "device": device,
        "gpu_name": torch.cuda.get_device_name(0) if device == "cuda" else None,
        "mode": mode,
        "cuda_free_before_gb": round(free_gb, 2),
        "cuda_total_gb": round(total_gb, 2),
        "peak_vram_t3_gb": round(peak_vram_p1, 2),
        "peak_vram_s3gen_gb": round(peak_vram_p2, 2),
        "peak_vram_gb": round(max(peak_vram_p1, peak_vram_p2), 2),
        "sample_rate": sr,
        "load_elapsed_sec": round(load_sec, 2),
        "phase1_elapsed_sec": round(phase1_sec, 2),
        "phase2_elapsed_sec": round(phase2_sec, 2),
        "total_elapsed_sec": round(time.perf_counter() - t_start, 2),
        "jobs": job_results,
    }


def _run_f5(jobs: list[dict[str, Any]], device: str) -> dict[str, Any]:
    from f5_tts.api import F5TTS

    t_start = time.perf_counter()
    if device == "cuda":
        torch.cuda.reset_peak_memory_stats()
    t_load = time.perf_counter()
    tts = F5TTS(device=device)
    load_sec = time.perf_counter() - t_load
    job_results: list[dict[str, Any]] = []

    for idx, job in enumerate(jobs):
        ref_file = job.get("voice_ref")
        if not ref_file:
            raise ValueError(f"F5-TTS backend requires `voice_ref` for job '{job['id']}'.")
        ref_path = Path(ref_file).expanduser().resolve()
        if not ref_path.is_file():
            raise FileNotFoundError(f"Voice reference WAV not found: {ref_path}")
        ref_text = str(job.get("ref_text") or "")
        speed = float(job.get("speed", 1.0))
        cfg_strength = float(job.get("cfg_weight", 2.0))
        t0 = time.perf_counter()
        wav, sr, _ = tts.infer(
            ref_file=str(ref_path),
            ref_text=ref_text,
            gen_text=str(job["text"]).strip(),
            speed=speed,
            cfg_strength=cfg_strength,
            seed=int(job.get("seed", 42 + idx)),
        )
        wav_np = _clean_edges_and_tail(np.asarray(wav, dtype=np.float32), sr=int(sr))
        out_path = Path(job["out_wav"]).expanduser().resolve()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        sf.write(str(out_path), wav_np, int(sr), subtype="PCM_16")
        dur = float(wav_np.size) / float(sr)
        n_words = max(1, len(str(job["text"]).split()))
        job_results.append(
            {
                "id": job["id"],
                "out_wav": str(out_path),
                "sample_rate": int(sr),
                "duration_sec": round(dur, 4),
                "word_count": n_words,
                "wpm": round((n_words / max(0.05, dur)) * 60.0, 1),
                "elapsed_sec": round(time.perf_counter() - t0, 3),
            }
        )

    peak_vram = (torch.cuda.max_memory_allocated() / 1e9) if device == "cuda" else 0.0
    return {
        "backend": "f5",
        "device": device,
        "gpu_name": torch.cuda.get_device_name(0) if device == "cuda" else None,
        "mode": f"f5_{device}",
        "peak_vram_gb": round(peak_vram, 2),
        "load_elapsed_sec": round(load_sec, 2),
        "total_elapsed_sec": round(time.perf_counter() - t_start, 2),
        "jobs": job_results,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Isolated GPU TTS worker invoked by paper2vid.")
    parser.add_argument("--backend", required=True, choices=["chatterbox", "f5"], help="GPU TTS engine.")
    parser.add_argument("--manifest", required=True, type=Path, help="Input JSON listing synthesis chunk jobs.")
    parser.add_argument("--out-manifest", required=True, type=Path, help="Output JSON summarizing WAV results.")
    parser.add_argument("--device", default="auto", choices=["auto", "cuda", "cpu"], help="Execution device.")
    args = parser.parse_args()

    payload = json.loads(args.manifest.expanduser().resolve().read_text(encoding="utf-8"))
    jobs = payload.get("jobs", [])
    if not jobs:
        raise ValueError("Worker manifest contains zero jobs.")

    device = _resolve_device(args.device)
    print(f"[tts_gpu_worker] backend={args.backend} device={device} jobs={len(jobs)}", flush=True)
    if args.backend == "chatterbox":
        summary = _run_chatterbox(jobs, device=device)
    else:
        summary = _run_f5(jobs, device=device)

    out_path = args.out_manifest.expanduser().resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(
        f"[tts_gpu_worker] Finished {len(jobs)} chunk(s) in {summary['total_elapsed_sec']:.2f}s "
        f"(load={summary['load_elapsed_sec']:.2f}s, peak_vram={summary['peak_vram_gb']:.2f} GB)",
        flush=True,
    )


if __name__ == "__main__":
    main()
