"""Per modality extraction. Deterministic work only, no model calls.

This is the cheap tier of the pipeline. Anything that can be read from the file
itself is read here, so the model is only asked for judgement.
"""
from __future__ import annotations

import json
import subprocess
import zipfile
from pathlib import Path
from typing import Any

TEXT_EXT = {".txt", ".md", ".markdown", ".csv", ".tsv", ".json", ".log",
            ".yaml", ".yml", ".xml", ".html", ".htm", ".rtf", ".srt", ".vtt"}
DOC_EXT = {".pdf", ".docx", ".doc", ".odt"}
SHEET_EXT = {".xlsx", ".xls", ".ods"}
SLIDE_EXT = {".pptx", ".ppt", ".odp"}
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".tif", ".tiff", ".bmp", ".heic"}
VIDEO_EXT = {".mp4", ".mov", ".avi", ".mkv", ".webm", ".m4v", ".mpg", ".mpeg"}
AUDIO_EXT = {".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg", ".opus", ".wma"}


def modality_for(filename: str) -> str:
    ext = Path(filename).suffix.lower()
    if ext in TEXT_EXT:
        return "text"
    if ext in DOC_EXT:
        return "document"
    if ext in SHEET_EXT:
        return "spreadsheet"
    if ext in SLIDE_EXT:
        return "presentation"
    if ext in IMAGE_EXT:
        return "image"
    if ext in VIDEO_EXT:
        return "video"
    if ext in AUDIO_EXT:
        return "audio"
    return "other"


# ------------------------------------------------------------------- text tier
def _read_text(path: str) -> str:
    raw = Path(path).read_bytes()
    try:
        import chardet
        enc = chardet.detect(raw[:200_000]).get("encoding") or "utf-8"
    except Exception:                                    # noqa: BLE001
        enc = "utf-8"
    return raw.decode(enc, errors="replace")


def _pdf(path: str) -> tuple[str, dict[str, Any]]:
    from pypdf import PdfReader
    reader = PdfReader(path)
    meta: dict[str, Any] = {"pages": len(reader.pages)}
    if reader.metadata:
        for k, v in reader.metadata.items():
            if v:
                meta[str(k).lstrip("/").lower()] = str(v)[:300]
    parts = []
    for page in reader.pages:
        try:
            parts.append(page.extract_text() or "")
        except Exception:                                # noqa: BLE001
            parts.append("")
    return "\n\n".join(parts), meta


def _docx(path: str) -> tuple[str, dict[str, Any]]:
    import docx
    d = docx.Document(path)
    paras = [p.text for p in d.paragraphs if p.text.strip()]
    for table in d.tables:
        for row in table.rows:
            cells = [c.text.strip() for c in row.cells if c.text.strip()]
            if cells:
                paras.append(" | ".join(cells))
    cp = d.core_properties
    meta = {"paragraphs": len(d.paragraphs), "tables": len(d.tables)}
    for attr in ("author", "title", "subject", "created", "modified"):
        val = getattr(cp, attr, None)
        if val:
            meta[attr] = str(val)[:300]
    return "\n".join(paras), meta


def _pptx(path: str) -> tuple[str, dict[str, Any]]:
    from pptx import Presentation
    prs = Presentation(path)
    out = []
    for i, slide in enumerate(prs.slides, 1):
        out.append(f"[slide {i}]")
        for shape in slide.shapes:
            if shape.has_text_frame and shape.text_frame.text.strip():
                out.append(shape.text_frame.text.strip())
        if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
            note = slide.notes_slide.notes_text_frame.text.strip()
            if note:
                out.append(f"[notes {i}] {note}")
    return "\n".join(out), {"slides": len(prs.slides)}


def _xlsx(path: str) -> tuple[str, dict[str, Any]]:
    import openpyxl
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    out, total = [], 0
    for ws in wb.worksheets:
        out.append(f"[sheet {ws.title}]")
        for r, row in enumerate(ws.iter_rows(values_only=True)):
            if r > 400:
                out.append("... truncated")
                break
            cells = [str(c) for c in row if c is not None]
            if cells:
                out.append(" | ".join(cells))
                total += 1
    meta = {"sheets": len(wb.worksheets), "rows_read": total,
            "sheet_names": ", ".join(ws.title for ws in wb.worksheets)[:300]}
    wb.close()
    return "\n".join(out), meta


def _image(path: str) -> tuple[str, dict[str, Any]]:
    from PIL import Image, ExifTags
    meta: dict[str, Any] = {}
    with Image.open(path) as im:
        meta.update({"width": im.width, "height": im.height,
                     "mode": im.mode, "format": im.format or ""})
        try:
            exif = im.getexif()
            for tag_id, val in exif.items():
                tag = ExifTags.TAGS.get(tag_id, str(tag_id))
                if tag in {"DateTime", "Make", "Model", "Software",
                           "Orientation", "ImageDescription", "Artist"}:
                    meta[f"exif_{tag.lower()}"] = str(val)[:200]
        except Exception:                                # noqa: BLE001
            pass
    # No vision model is wired in this PoC. Captioning is a pipeline extension:
    # add a VLM node in graph.py and populate `text` here.
    return "", meta


def _av(path: str) -> tuple[str, dict[str, Any]]:
    """ffprobe technical metadata. Transcription is an explicit extension point."""
    meta: dict[str, Any] = {}
    try:
        out = subprocess.run(
            ["ffprobe", "-v", "quiet", "-print_format", "json",
             "-show_format", "-show_streams", path],
            capture_output=True, text=True, timeout=120)
        probe = json.loads(out.stdout or "{}")
        fmt = probe.get("format", {})
        for k in ("duration", "bit_rate", "format_long_name", "nb_streams"):
            if fmt.get(k):
                meta[k] = str(fmt[k])[:200]
        for tag, val in (fmt.get("tags") or {}).items():
            meta[f"tag_{tag.lower()}"] = str(val)[:200]
        for s in probe.get("streams", []):
            kind = s.get("codec_type")
            if kind == "video":
                meta.update({"video_codec": s.get("codec_name", ""),
                             "width": s.get("width", ""), "height": s.get("height", ""),
                             "fps": s.get("r_frame_rate", "")})
            elif kind == "audio":
                meta.update({"audio_codec": s.get("codec_name", ""),
                             "sample_rate": s.get("sample_rate", ""),
                             "channels": s.get("channels", "")})
    except Exception as exc:                             # noqa: BLE001
        meta["ffprobe_error"] = str(exc)[:200]
    meta["transcription"] = "not enabled in this PoC"
    return "", meta


def _zip_like(path: str) -> dict[str, Any]:
    try:
        with zipfile.ZipFile(path) as z:
            return {"archive_entries": len(z.namelist())}
    except Exception:                                    # noqa: BLE001
        return {}


def extract(path: str, filename: str, modality: str) -> tuple[str, dict[str, Any]]:
    """Return (text, technical_metadata). Never raises: failure is metadata."""
    ext = Path(filename).suffix.lower()
    try:
        if modality == "text":
            return _read_text(path), {}
        if modality == "document":
            if ext == ".pdf":
                return _pdf(path)
            if ext == ".docx":
                return _docx(path)
            return "", {"note": f"no extractor for {ext}, metadata only"}
        if modality == "presentation":
            if ext == ".pptx":
                return _pptx(path)
            return "", {"note": f"no extractor for {ext}, metadata only"}
        if modality == "spreadsheet":
            if ext in {".xlsx", ".xlsm"}:
                return _xlsx(path)
            return "", {"note": f"no extractor for {ext}, metadata only"}
        if modality == "image":
            return _image(path)
        if modality in {"video", "audio"}:
            return _av(path)
        return "", _zip_like(path)
    except Exception as exc:                             # noqa: BLE001
        return "", {"extract_error": f"{type(exc).__name__}: {exc}"[:400]}
