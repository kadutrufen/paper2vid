#!/usr/bin/env python3
"""Stage 1: Extract structured text, embedded figures, and page preview PNGs from a PDF manuscript."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import statistics
import sys
from pathlib import Path
from typing import Any

import pymupdf as fitz

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import DEFAULT_PAGE_DPI, DEFAULT_WORK_DIR

STANDARD_HEADINGS = {
    "abstract",
    "introduction",
    "background",
    "related work",
    "related works",
    "prior work",
    "preliminaries",
    "overview",
    "method",
    "methods",
    "methodology",
    "approach",
    "materials and methods",
    "model",
    "architecture",
    "framework",
    "system design",
    "implementation",
    "experiments",
    "experimental setup",
    "evaluation",
    "results",
    "results and discussion",
    "analysis",
    "ablation",
    "ablation study",
    "discussion",
    "limitations",
    "future work",
    "conclusion",
    "conclusions",
    "broader impact",
    "ethics statement",
    "acknowledgments",
    "acknowledgements",
    "references",
    "bibliography",
    "appendix",
    "supplementary material",
}

NUMBERED_HEADING_RE = re.compile(
    r"^(?:(?:[1-9]\d?(?:\.\d+){0,2})|(?:[IVX]{1,4})|(?:[A-Z]))[.)]?\s+[A-Z][A-Za-z0-9 ,:\-–—/()]{2,90}$"
)
CAPTION_RE = re.compile(r"^(?:Fig(?:ure|\.)?|Scheme|Chart|Diagram)\s*\d+[A-Za-z]?\s*[:.\-–—]", re.IGNORECASE)
YEAR_RE = re.compile(r"\b(19[89]\d|20[0-3]\d)\b")
WHITESPACE_RE = re.compile(r"\s+")


def sanitize_paper_id(raw: str) -> str:
    """Turn an arbitrary filename stem or label into a clean directory slug."""
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", raw.strip()).strip("_").lower()
    return slug or "paper"


def clean_text(text: str) -> str:
    """Normalize hyphenated PDF line wraps and extraneous whitespace."""
    text = text.replace("\u00ad", "")
    text = re.sub(r"(\w)-\s*\n\s*(\w)", r"\1\2", text)
    text = re.sub(r"[ \t]*\n[ \t]*", " ", text)
    return WHITESPACE_RE.sub(" ", text).strip()


def _estimate_body_font_size(doc: fitz.Document) -> float:
    sizes: list[float] = []
    for page in doc:
        page_dict = page.get_text("dict")
        for block in page_dict.get("blocks", []):
            if block.get("type") != 0:
                continue
            for line in block.get("lines", []):
                for span in line.get("spans", []):
                    txt = span.get("text", "").strip()
                    size = float(span.get("size", 0.0))
                    if len(txt) >= 20 and 5.0 <= size <= 20.0:
                        sizes.extend([round(size, 1)] * min(len(txt) // 20, 10))
    return statistics.median(sizes) if sizes else 10.0


def _line_stats(line: dict[str, Any]) -> tuple[str, float, bool]:
    parts: list[str] = []
    weighted_size = 0.0
    total_chars = 0
    bold_chars = 0
    for span in line.get("spans", []):
        txt = span.get("text", "")
        if not txt.strip():
            parts.append(" ")
            continue
        parts.append(txt)
        n = len(txt.strip())
        size = float(span.get("size", 0.0))
        flags = int(span.get("flags", 0))
        font_name = str(span.get("font", "")).lower()
        is_bold = bool(flags & 16) or any(tok in font_name for tok in ("bold", "bx", "demi", "semibold", "medi"))
        weighted_size += size * n
        total_chars += n
        if is_bold:
            bold_chars += n
    text = WHITESPACE_RE.sub(" ", "".join(parts)).strip()
    avg_size = (weighted_size / total_chars) if total_chars else 0.0
    mostly_bold = (bold_chars / total_chars) >= 0.6 if total_chars else False
    return text, avg_size, mostly_bold


def _is_heading(text: str, avg_size: float, is_bold: bool, body_size: float) -> bool:
    if not text or len(text) < 3 or len(text) > 105:
        return False
    if text.endswith(".") and not re.match(r"^[0-9]+\.$", text):
        return False
    if CAPTION_RE.match(text):
        return False
    if sum(ch.isalpha() for ch in text) < 3:
        return False

    normalized = re.sub(r"^(?:[1-9]\d?(?:\.\d+){0,2}|[IVX]{1,4})[.)]?\s*", "", text).strip().rstrip(":").lower()
    if normalized in STANDARD_HEADINGS and (avg_size >= body_size * 0.92 or is_bold or text.isupper()):
        return True
    if NUMBERED_HEADING_RE.match(text) and (avg_size >= body_size * 1.05 or is_bold):
        return True
    if avg_size >= body_size * 1.18 and len(text.split()) <= 14:
        return True
    if is_bold and avg_size >= body_size * 1.06 and len(text.split()) <= 10:
        return True
    return False


def _detect_title_and_header(first_page: fitz.Page, metadata: dict[str, Any], body_size: float) -> tuple[str, str]:
    page_height = first_page.rect.height
    candidates: list[tuple[float, float, str]] = []
    for block in first_page.get_text("dict").get("blocks", []):
        if block.get("type") != 0:
            continue
        bbox = block.get("bbox", (0, 0, 0, 0))
        if bbox[1] > page_height * 0.45:
            continue
        lines_text: list[str] = []
        sizes: list[float] = []
        for line in block.get("lines", []):
            txt, avg_size, _ = _line_stats(line)
            if txt and not re.match(r"^(?:arXiv:|preprint|published|accepted|proceedings)", txt, re.IGNORECASE):
                lines_text.append(txt)
                sizes.append(avg_size)
        if lines_text and sizes:
            max_s = max(sizes)
            joined = WHITESPACE_RE.sub(" ", " ".join(lines_text)).strip()
            if max_s >= body_size * 1.25 and 8 <= len(joined) <= 280:
                candidates.append((max_s, bbox[1], joined))

    title = ""
    title_bottom_y = 0.0
    if candidates:
        max_font = max(c[0] for c in candidates)
        top_lines = sorted([c for c in candidates if c[0] >= max_font * 0.9], key=lambda c: c[1])
        title = WHITESPACE_RE.sub(" ", " ".join(c[2] for c in top_lines)).strip()
        title_bottom_y = top_lines[-1][1]

    meta_title = (metadata.get("title") or "").strip()
    if not title and meta_title and len(meta_title) >= 6:
        title = meta_title

    author = (metadata.get("author") or "").strip()
    if not author:
        header_chunks: list[str] = []
        for block in first_page.get_text("dict").get("blocks", []):
            if block.get("type") != 0:
                continue
            y0 = block.get("bbox", (0, 0, 0, 0))[1]
            if title_bottom_y < y0 < page_height * 0.42:
                txt = clean_text(
                    "\n".join(_line_stats(line)[0] for line in block.get("lines", []))
                )
                if re.match(r"^abstract\b", txt, re.IGNORECASE):
                    break
                if txt and "@" not in txt and len(txt) <= 180:
                    header_chunks.append(txt)
                if len(header_chunks) >= 2:
                    break
        author = "; ".join(header_chunks)

    return title, author


def _detect_year(first_page_text: str, metadata: dict[str, Any]) -> int | None:
    for key in ("creationDate", "modDate"):
        raw = str(metadata.get(key) or "")
        match = re.search(r"D:(19[89]\d|20[0-3]\d)", raw)
        if match:
            return int(match.group(1))
    matches = YEAR_RE.findall(first_page_text[:2500])
    if matches:
        return int(matches[-1])
    return None


def _extract_sections(doc: fitz.Document, body_size: float, title: str) -> tuple[str, list[dict[str, Any]]]:
    sections: list[dict[str, Any]] = []
    current_heading = "Front Matter"
    current_lines: list[str] = []
    current_start = 1
    current_end = 1
    title_norm = title.lower().strip()

    def flush() -> None:
        text = clean_text("\n".join(current_lines))
        if not text:
            return
        heading_clean = current_heading.rstrip(":").strip()
        norm = re.sub(r"^(?:[1-9]\d?(?:\.\d+){0,2}|[IVX]{1,4})[.)]?\s*", "", heading_clean).strip().lower()
        sections.append(
            {
                "heading": heading_clean,
                "text": text,
                "word_count": len(text.split()),
                "page_start": current_start,
                "page_end": current_end,
                "is_references": norm in {"references", "bibliography"},
            }
        )

    for page_idx, page in enumerate(doc, start=1):
        blocks = sorted(
            page.get_text("dict").get("blocks", []),
            key=lambda b: (round(b.get("bbox", (0, 0, 0, 0))[1], 1), round(b.get("bbox", (0, 0, 0, 0))[0], 1)),
        )
        for block in blocks:
            if block.get("type") != 0:
                continue
            for line in block.get("lines", []):
                text, avg_size, is_bold = _line_stats(line)
                if not text:
                    continue
                if page_idx == 1 and title_norm and text.lower() in title_norm:
                    continue

                inline_abs = re.match(r"^abstract\s*[:.\-–—]\s*(.+)$", text, re.IGNORECASE)
                if inline_abs and page_idx <= 2:
                    flush()
                    current_heading = "Abstract"
                    current_lines = [inline_abs.group(1)]
                    current_start = page_idx
                    current_end = page_idx
                    continue

                if _is_heading(text, avg_size, is_bold, body_size):
                    flush()
                    current_heading = text
                    current_lines = []
                    current_start = page_idx
                    current_end = page_idx
                else:
                    current_lines.append(text)
                    current_end = page_idx
    flush()

    abstract = ""
    filtered_sections: list[dict[str, Any]] = []
    for sec in sections:
        if not abstract and sec["heading"].strip().lower() == "abstract":
            abstract = sec["text"]
        filtered_sections.append(sec)

    if not abstract and filtered_sections:
        first_page_text = clean_text(doc[0].get_text("text")) if len(doc) else ""
        abs_match = re.search(
            r"\babstract\b[:.\-–—\s]*(.{80,2200}?)(?=\b(?:1\.?\s+introduction|keywords|index terms)\b)",
            first_page_text,
            re.IGNORECASE,
        )
        if abs_match:
            abstract = abs_match.group(1).strip()

    return abstract, filtered_sections


def _find_nearest_caption(page: fitz.Page, img_rect: fitz.Rect | None) -> str:
    captions: list[tuple[fitz.Rect, str]] = []
    for block in page.get_text("blocks"):
        if len(block) < 5:
            continue
        x0, y0, x1, y1, txt = block[:5]
        cleaned = clean_text(str(txt))
        if CAPTION_RE.match(cleaned):
            captions.append((fitz.Rect(x0, y0, x1, y1), cleaned))
    if not captions:
        return ""
    if img_rect is None:
        return captions[0][1]

    def distance(cap_rect: fitz.Rect) -> float:
        dx = max(0.0, max(img_rect.x0 - cap_rect.x1, cap_rect.x0 - img_rect.x1))
        dy = max(0.0, max(img_rect.y0 - cap_rect.y1, cap_rect.y0 - img_rect.y1))
        above_penalty = 25.0 if cap_rect.y1 < img_rect.y0 else 0.0
        return dy + dx * 0.5 + above_penalty

    return min(captions, key=lambda item: distance(item[0]))[1]


def _render_xref_to_rgb_png(doc: fitz.Document, xref: int, smask: int) -> tuple[bytes, int, int]:
    base_pix = fitz.Pixmap(doc, xref)
    try:
        if smask > 0:
            mask_pix = fitz.Pixmap(doc, smask)
            try:
                if base_pix.n - base_pix.alpha != 3:
                    base_pix = fitz.Pixmap(fitz.csRGB, base_pix)
                pix = fitz.Pixmap(base_pix, mask_pix)
            finally:
                mask_pix = None
        else:
            pix = base_pix

        if pix.colorspace is None or pix.colorspace.n != 3:
            pix = fitz.Pixmap(fitz.csRGB, pix)

        if pix.alpha:
            white_bg = fitz.Pixmap(fitz.csRGB, pix.irect, False)
            white_bg.clear_with(255)
            white_bg.copy(pix, pix.irect)
            pix = white_bg

        return pix.tobytes("png"), pix.width, pix.height
    finally:
        base_pix = None


def _extract_figures(
    doc: fitz.Document,
    figures_dir: Path,
    paper_dir: Path,
    min_width: int,
    min_height: int,
) -> list[dict[str, Any]]:
    figures_dir.mkdir(parents=True, exist_ok=True)
    seen_xrefs: set[int] = set()
    seen_hashes: set[str] = set()
    figures: list[dict[str, Any]] = []
    fig_counter = 0

    for page_idx, page in enumerate(doc, start=1):
        for img_info in page.get_images(full=True):
            xref = int(img_info[0])
            smask = int(img_info[1])
            width = int(img_info[2])
            height = int(img_info[3])
            if xref in seen_xrefs:
                continue
            seen_xrefs.add(xref)
            if width < min_width or height < min_height:
                continue

            try:
                png_bytes, out_w, out_h = _render_xref_to_rgb_png(doc, xref, smask)
            except Exception as exc:
                print(f"[extract_pdf] Skipping xref={xref} on page {page_idx}: {exc}", file=sys.stderr)
                continue

            if out_w < min_width or out_h < min_height:
                continue

            digest = hashlib.sha256(png_bytes).hexdigest()
            if digest in seen_hashes:
                continue
            seen_hashes.add(digest)

            fig_counter += 1
            filename = f"fig_p{page_idx:02d}_{fig_counter:02d}.png"
            out_path = figures_dir / filename
            out_path.write_bytes(png_bytes)

            rects = page.get_image_rects(xref)
            caption = _find_nearest_caption(page, rects[0] if rects else None)
            figures.append(
                {
                    "id": f"fig_{fig_counter:02d}",
                    "filename": filename,
                    "path": str(out_path.relative_to(paper_dir)),
                    "abs_path": str(out_path.resolve()),
                    "page": page_idx,
                    "width": out_w,
                    "height": out_h,
                    "aspect_ratio": round(out_w / out_h, 3),
                    "caption": caption,
                    "xref": xref,
                }
            )
    return figures


def _render_page_thumbnails(
    doc: fitz.Document,
    pages_dir: Path,
    paper_dir: Path,
    dpi: int,
) -> list[dict[str, Any]]:
    """Render each PDF page to a PNG thumbnail so vector-only charts can be inspected and cropped."""
    pages_dir.mkdir(parents=True, exist_ok=True)
    rendered: list[dict[str, Any]] = []
    width_pad = max(2, len(str(len(doc))))
    for page_idx, page in enumerate(doc, start=1):
        pix = page.get_pixmap(dpi=dpi, colorspace=fitz.csRGB, alpha=False)
        filename = f"page_{page_idx:0{width_pad}d}.png"
        out_path = pages_dir / filename
        pix.save(str(out_path))
        captions = []
        for block in page.get_text("blocks"):
            if len(block) >= 5:
                cleaned = clean_text(str(block[4]))
                if CAPTION_RE.match(cleaned):
                    captions.append(cleaned[:180])
        rendered.append(
            {
                "page": page_idx,
                "filename": filename,
                "path": str(out_path.relative_to(paper_dir)),
                "abs_path": str(out_path.resolve()),
                "width": pix.width,
                "height": pix.height,
                "dpi": dpi,
                "captions_detected": captions,
            }
        )
    return rendered


def _extract_tables(pdf_path: Path, max_tables: int = 12) -> list[dict[str, Any]]:
    import pdfplumber

    tables: list[dict[str, Any]] = []
    with pdfplumber.open(str(pdf_path)) as pdf:
        for page_idx, page in enumerate(pdf.pages, start=1):
            for tbl in page.extract_tables() or []:
                cleaned_rows = [
                    [WHITESPACE_RE.sub(" ", (cell or "")).strip() for cell in row]
                    for row in tbl
                    if row and any((cell or "").strip() for cell in row)
                ]
                if len(cleaned_rows) >= 2:
                    tables.append(
                        {
                            "page": page_idx,
                            "rows": cleaned_rows[:12],
                            "total_rows": len(cleaned_rows),
                            "total_cols": max(len(r) for r in cleaned_rows),
                        }
                    )
                if len(tables) >= max_tables:
                    return tables
    return tables


def extract_pdf(
    pdf_path: Path,
    paper_id: str | None = None,
    work_dir: Path = DEFAULT_WORK_DIR,
    min_width: int = 400,
    min_height: int = 300,
    render_pages: bool = True,
    page_dpi: int = DEFAULT_PAGE_DPI,
    include_tables: bool = False,
) -> Path:
    """Extract structured sections, filtered raster figures, and page thumbnails to 04_results/<paper_id>/."""
    pdf_path = pdf_path.expanduser().resolve()
    if not pdf_path.is_file():
        raise FileNotFoundError(f"PDF not found: {pdf_path}")

    resolved_id = sanitize_paper_id(paper_id or pdf_path.stem)
    paper_dir = work_dir.expanduser().resolve() / resolved_id
    figures_dir = paper_dir / "figures"
    pages_dir = paper_dir / "pages"
    paper_dir.mkdir(parents=True, exist_ok=True)

    with fitz.open(str(pdf_path)) as doc:
        metadata = doc.metadata or {}
        body_size = _estimate_body_font_size(doc)
        first_page_text = doc[0].get_text("text") if len(doc) else ""
        title, authors_raw = _detect_title_and_header(doc[0], metadata, body_size) if len(doc) else ("", "")
        year = _detect_year(first_page_text, metadata)
        abstract, sections = _extract_sections(doc, body_size, title)
        figures = _extract_figures(doc, figures_dir, paper_dir, min_width=min_width, min_height=min_height)
        pages = _render_page_thumbnails(doc, pages_dir, paper_dir, dpi=page_dpi) if render_pages else []
        page_count = len(doc)

    tables = _extract_tables(pdf_path) if include_tables else []
    payload: dict[str, Any] = {
        "paper_id": resolved_id,
        "source_pdf": str(pdf_path),
        "page_count": page_count,
        "body_font_size": body_size,
        "title": title or pdf_path.stem,
        "authors_raw": authors_raw,
        "year": year,
        "abstract": abstract,
        "section_count": len(sections),
        "sections": sections,
        "figure_filter": {"min_width": min_width, "min_height": min_height},
        "figure_count": len(figures),
        "figures": figures,
        "page_thumbnails_rendered": render_pages,
        "page_thumbnail_dpi": page_dpi if render_pages else None,
        "pages": pages,
        "tables": tables,
    }

    out_json = paper_dir / "paper_extracted.json"
    out_json.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return out_json


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Extract structured text, embedded figures, and 120 DPI page previews from a PDF."
    )
    parser.add_argument("--pdf", required=True, type=Path, help="Path to the manuscript PDF.")
    parser.add_argument("--paper-id", default=None, help="Output folder name inside 04_results/ (defaults to PDF stem).")
    parser.add_argument(
        "--results-dir",
        "--work-dir",
        dest="work_dir",
        default=DEFAULT_WORK_DIR,
        type=Path,
        help="Base results directory (default: 04_results).",
    )
    parser.add_argument("--min-width", default=400, type=int, help="Minimum embedded figure width in px.")
    parser.add_argument("--min-height", default=300, type=int, help="Minimum embedded figure height in px.")
    parser.add_argument(
        "--no-render-pages",
        action="store_true",
        help="Skip rendering 120 DPI PNG thumbnails into pages/.",
    )
    parser.add_argument("--page-dpi", default=DEFAULT_PAGE_DPI, type=int, help="Page thumbnail DPI (default: 120).")
    parser.add_argument("--extract-tables", action="store_true", help="Also extract table previews with pdfplumber.")
    args = parser.parse_args()

    out_path = extract_pdf(
        pdf_path=args.pdf,
        paper_id=args.paper_id,
        work_dir=args.work_dir,
        min_width=args.min_width,
        min_height=args.min_height,
        render_pages=not args.no_render_pages,
        page_dpi=args.page_dpi,
        include_tables=args.extract_tables,
    )
    data = json.loads(out_path.read_text(encoding="utf-8"))
    print(
        f"[extract_pdf] Wrote {out_path} "
        f"(pages={data['page_count']}, thumbnails={len(data['pages'])}, "
        f"sections={data['section_count']}, figures={data['figure_count']})"
    )


if __name__ == "__main__":
    main()
