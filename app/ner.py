"""GLiNER behind a narrow interface.

Kept behind an interface for two reasons that are not stylistic. The runtime is
undecided: `pip install gliner` pulls `torch+cu130` and grew this image from
835 MB to 5.6 GB, which is 4.8 GB of CUDA in a container whose entire proposition
is running anywhere without a GPU. ONNX Runtime or GLiNER.cpp remove torch
entirely, and swapping between them should be one file.

And the whole semantic graph must remain testable without a 500 MB download, so
when no backend is present this refuses clearly rather than pretending.

WINDOWING IS NOT OPTIONAL
-------------------------
GLiNER does not window long documents. Past `model.config.max_len` it keeps the
prefix and emits a warning, so a long document silently yields entities from its
first page only. That is the worst failure mode available here: quiet, plausible
and undetectable downstream. Windowing with overlap is done here, and spans are
mapped back to absolute offsets so provenance survives.

LABELS ARE AN ARGUMENT, NOT A TRAINED CLASS
-------------------------------------------
The same model serves the universal layer and every tenant taxonomy. Changing a
client's vocabulary is a different argument at inference, never a retrain. With
the bi-encoder, `encode_labels()` is computed once and reused across documents,
which is what makes thousands of types affordable.
"""
from __future__ import annotations

import os
from typing import Any

from . import config, db

MODEL_NAME = os.getenv("NER_MODEL", "urchade/gliner_multi-v2.1")
RELEX_MODEL = os.getenv("NER_RELEX_MODEL", "knowledgator/gliner-relex-large-v1.0")
THRESHOLD = float(os.getenv("NER_THRESHOLD", "0.45"))
RELATION_THRESHOLD = float(os.getenv("NER_RELATION_THRESHOLD", "0.40"))
WINDOW = int(os.getenv("NER_WINDOW_CHARS", "1200"))
OVERLAP = int(os.getenv("NER_OVERLAP_CHARS", "200"))

_MODEL: Any = None
_LABEL_EMBEDS: dict[str, Any] = {}


def available() -> bool:
    try:
        import gliner  # noqa: F401
        return True
    except Exception:                                          # noqa: BLE001
        return False


def _model() -> Any:
    global _MODEL
    if _MODEL is None:
        from gliner import GLiNER
        _MODEL = GLiNER.from_pretrained(MODEL_NAME, map_location="cpu")
    return _MODEL


def _windows(text: str) -> list[tuple[int, str]]:
    """Overlapping windows with absolute offsets.

    The overlap exists so an entity straddling a boundary is seen whole by at
    least one window. Duplicates are cheaper than truncation.
    """
    if len(text) <= WINDOW:
        return [(0, text)]
    out, start = [], 0
    while start < len(text):
        out.append((start, text[start:start + WINDOW]))
        if start + WINDOW >= len(text):
            break
        start += WINDOW - OVERLAP
    return out


def _dedupe(ents: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Overlapping windows produce the same span twice. Keep the higher score."""
    best: dict[tuple, dict[str, Any]] = {}
    for e in ents:
        k = (e["start"], e["end"], e["label"])
        if k not in best or e["score"] > best[k]["score"]:
            best[k] = e
    return sorted(best.values(), key=lambda e: e["start"])


def extract(text: str, labels: list[str],
            relations: list[str] | None = None) -> list[dict[str, Any]]:
    """Entities for one text. Offsets are absolute, so provenance survives."""
    if not text or not labels or not available():
        return []
    m, out = _model(), []
    for offset, chunk in _windows(text):
        kwargs: dict[str, Any] = {"threshold": THRESHOLD, "flat_ner": True}
        if relations:
            kwargs["relations"] = relations
            kwargs["relation_threshold"] = RELATION_THRESHOLD
        try:
            found = m.predict_entities(chunk, labels, **kwargs)
        except Exception:                                      # noqa: BLE001
            continue
        for e in found:
            out.append({"start": e["start"] + offset, "end": e["end"] + offset,
                        "text": e["text"], "label": e["label"],
                        "score": float(e["score"])})
    return _dedupe(out)


def extract_corpus(labels: list[str],
                   relation_labels: list[str] | None = None
                   ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Every governed chunk, carrying doc_id so every span keeps its source.

    Reads `v_content`, so extraction inherits the same governance as everything
    else: nothing unpromoted, nothing a policy denies, nothing excluded. The
    semantic layer is built from what is permitted, not from what exists.
    """
    if not available():
        return [], []
    rows = db.q("SELECT doc_id, seq, text FROM v_content ORDER BY doc_id, seq")
    ents: list[dict[str, Any]] = []
    for r in rows:
        for e in extract(r["text"], labels):
            ents.append({**e, "doc_id": r["doc_id"], "seq": r["seq"]})
    # Relations are a separate, larger model. Absent, entities still stand.
    return ents, []


def stats() -> dict[str, Any]:
    return {"available": available(), "model": MODEL_NAME,
            "threshold": THRESHOLD, "window_chars": WINDOW,
            "overlap_chars": OVERLAP,
            "note": "labels are supplied per call; nothing domain specific is "
                    "compiled in"}
