#!/usr/bin/env python3
"""Crop a vector or composite figure region from a PDF page using normalized (0..1) coordinates."""

from __future__ import annotations

import argparse
from pathlib import Path

import pymupdf


def parse_bbox(raw: str) -> tuple[float, float, float, float]:
    """Parse 'x0,y0,x1,y1' normalized coordinates within [0, 1]."""
    parts = [p.strip() for p in raw.split(",")]
    if len(parts) != 4:
        raise argparse.ArgumentTypeError(f"Expected 4 comma-separated floats 'x0,y0,x1,y1', got '{raw}'.")
    try:
        x0, y0, x1, y1 = (float(p) for p in parts)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"Non-numeric coordinate in bbox '{raw}': {exc}") from exc
    if not (0.0 <= x0 < x1 <= 1.0 and 0.0 <= y0 < y1 <= 1.0):
        raise argparse.ArgumentTypeError(
            f"Normalized bbox must satisfy 0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1, got {(x0, y0, x1, y1)}."
        )
    return x0, y0, x1, y1


def crop_figure(
    pdf_path: Path,
    page_number: int,
    bbox: tuple[float, float, float, float],
    out_path: Path,
    dpi: int = 300,
    pad: float = 0.0,
) -> tuple[Path, int, int]:
    """Render a normalized rectangular PDF crop to an opaque RGB PNG at high resolution."""
    pdf_path = pdf_path.expanduser().resolve()
    if not pdf_path.is_file():
        raise FileNotFoundError(f"PDF not found: {pdf_path}")
    if dpi < 36 or dpi > 1200:
        raise ValueError(f"DPI should be between 36 and 1200, got {dpi}.")

    x0, y0, x1, y1 = bbox
    x0 = max(0.0, x0 - pad)
    y0 = max(0.0, y0 - pad)
    x1 = min(1.0, x1 + pad)
    y1 = min(1.0, y1 + pad)

    with pymupdf.open(str(pdf_path)) as doc:
        if page_number < 1 or page_number > len(doc):
            raise ValueError(f"Page {page_number} out of range (PDF has {len(doc)} pages).")
        page = doc[page_number - 1]
        rect = page.rect
        clip = pymupdf.Rect(
            rect.x0 + x0 * rect.width,
            rect.y0 + y0 * rect.height,
            rect.x0 + x1 * rect.width,
            rect.y0 + y1 * rect.height,
        )
        pix = page.get_pixmap(dpi=dpi, clip=clip, colorspace=pymupdf.csRGB, alpha=False)

    out_path = out_path.expanduser().resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    pix.save(str(out_path))
    return out_path, pix.width, pix.height


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Crop a vector figure or subpanel from a PDF page using normalized 0..1 bbox coordinates."
    )
    parser.add_argument("--pdf", required=True, type=Path, help="Path to the input manuscript PDF.")
    parser.add_argument("--page", required=True, type=int, help="1-based page number.")
    parser.add_argument(
        "--bbox",
        required=True,
        type=parse_bbox,
        help="Normalized top-left to bottom-right bounding box: x0,y0,x1,y1 (each in 0..1).",
    )
    parser.add_argument("--dpi", default=300, type=int, help="Output render DPI (default: 300).")
    parser.add_argument(
        "--pad",
        default=0.0,
        type=float,
        help="Optional normalized padding margin added around bbox before clamping (default: 0.0).",
    )
    parser.add_argument("--out", required=True, type=Path, help="Destination PNG file path.")
    args = parser.parse_args()

    saved, width, height = crop_figure(
        pdf_path=args.pdf,
        page_number=args.page,
        bbox=args.bbox,
        out_path=args.out,
        dpi=args.dpi,
        pad=args.pad,
    )
    print(f"[crop_figure] Saved {saved} ({width}x{height} px @ {args.dpi} DPI, {saved.stat().st_size / 1024:.1f} KB)")


if __name__ == "__main__":
    main()
