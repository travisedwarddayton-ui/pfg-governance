"""Configuration. Everything is an environment variable with a working default,
so the container runs with `docker run` and no arguments."""
from __future__ import annotations

import os

# ---------------------------------------------------------------- object store
MINIO_ENDPOINT = os.getenv("MINIO_ENDPOINT", "127.0.0.1:9000")
MINIO_ACCESS_KEY = os.getenv("MINIO_ROOT_USER", "pfgadmin")
MINIO_SECRET_KEY = os.getenv("MINIO_ROOT_PASSWORD", "pfgadmin123")
MINIO_SECURE = os.getenv("MINIO_SECURE", "0") == "1"

BUCKET_QUARANTINE = "pfg-quarantine"   # everything lands here first
BUCKET_GOVERNED = "pfg-governed"       # promoted only after classification
BUCKET_DERIVED = "pfg-derived"         # parquet extracts

# ---------------------------------------------------------------------- duckdb
DUCKDB_PATH = os.getenv("DUCKDB_PATH", "/data/duckdb/pfg.duckdb")

# ------------------------------------------------------------------- local llm
# Points at the vLLM server on the host. In Docker use host.docker.internal,
# which the entrypoint maps via --add-host=host.docker.internal:host-gateway.
LLM_BASE_URL = os.getenv("LLM_BASE_URL", "http://host.docker.internal:8000/v1")
LLM_MODEL = os.getenv("LLM_MODEL", "qwen3-30b")
LLM_API_KEY = os.getenv("LLM_API_KEY", "not-needed")

# Per task model selection. The two jobs have OPPOSITE cost and risk profiles:
#
#   policy compilation   rare, small input, HIGH stakes. One bad rule silently
#                        breaks every downstream decision. Use the best model.
#   classification       every single file, high volume, fails closed on error.
#                        This is where the inference bill lives. Use the smallest
#                        model that holds the schema.
#
# Both default to the same endpoint so the PoC runs with one server. Point
# LLM_MODEL_CLASSIFY at a 3B to 7B once throughput is measured.
LLM_MODEL_POLICY = os.getenv("LLM_MODEL_POLICY", LLM_MODEL)
LLM_MODEL_CLASSIFY = os.getenv("LLM_MODEL_CLASSIFY", LLM_MODEL)
LLM_TIMEOUT = int(os.getenv("LLM_TIMEOUT", "180"))
LLM_ENABLED = os.getenv("LLM_ENABLED", "1") == "1"

# Chunking. The served model reports max_model_len 24576, so keep a wide margin
# for the prompt scaffold and the JSON response.
CHUNK_CHARS = int(os.getenv("CHUNK_CHARS", "6000"))
CHUNK_OVERLAP = int(os.getenv("CHUNK_OVERLAP", "400"))
MAX_CHUNKS_TO_CLASSIFY = int(os.getenv("MAX_CHUNKS_TO_CLASSIFY", "4"))
# Entity extraction reads the WHOLE document in windows of MAX_CHUNKS_TO_CLASSIFY,
# not just the first one. This caps the work: at 4 chunks per window, 12 windows
# is a 48 chunk document, longer than anything in the corpus. Classification is
# deliberately NOT windowed: judging sensitivity does not improve with more of
# the same document, and the cost is per call.
MAX_ENTITY_WINDOWS = int(os.getenv("MAX_ENTITY_WINDOWS", "12"))

# --------------------------------------------------------------------- service
APP_HOST = os.getenv("APP_HOST", "0.0.0.0")
APP_PORT = int(os.getenv("APP_PORT", "8080"))
UPLOAD_TMP = os.getenv("UPLOAD_TMP", "/data/tmp")

# ------------------------------------------------------------------ governance
# Sensitivity levels, ordered. Raw text is refused at or above the gate.
SENSITIVITY_ORDER = ["public", "internal", "confidential", "personal", "special_category"]
RAW_TEXT_GATE = os.getenv("RAW_TEXT_GATE", "personal")
MIN_COHORT_SIZE = int(os.getenv("MIN_COHORT_SIZE", "5"))

# CONTROLLED VOCABULARY. This is not tidiness, it is the thing that makes
# policy-as-data work. The classifier and the policy compiler are two separate
# model calls; if both emit free text the tags never align, and a rule that says
# "health" silently fails to match a document tagged "medical_conditions". Both
# sides are pinned to this list.
PERSONAL_DATA_TYPES = [
    "name", "contact", "identifier", "date_of_birth", "location",
    "health", "biometric", "financial", "payroll", "employment",
    "trainee_record", "member_record", "behavioural", "other",
]

# PFG brands, used to tag documents. Drawn from the group's own structure.
BRANDS = ["Group", "Les Mills", "HBX", "Planet Aqua", "Jobifit", "Planet Formation"]


# ------------------------------------------------------------- media pipeline
# Keyframes: scene detection first, interval sampling as fallback. NOT every
# frame: adjacent frames are near identical, so all-frames costs ~500x more for
# no additional information. Raise KEYFRAME_MAX if a client needs denser cover.
KEYFRAME_MAX = int(os.getenv("KEYFRAME_MAX", "24"))
KEYFRAME_SCENE_THRESHOLD = float(os.getenv("KEYFRAME_SCENE_THRESHOLD", "0.35"))
KEYFRAME_WIDTH = int(os.getenv("KEYFRAME_WIDTH", "640"))
MEDIA_TIMEOUT = int(os.getenv("MEDIA_TIMEOUT", "900"))

# Transcription. faster-whisper is CTranslate2, not torch, so CPU here does not
# breach the always-GPU rule for torch services. Set WHISPER_DEVICE=cuda in
# production and give transcription its own capacity.
ENABLE_WHISPER = os.getenv("ENABLE_WHISPER", "1") == "1"
WHISPER_MODEL = os.getenv("WHISPER_MODEL", "base")
WHISPER_DEVICE = os.getenv("WHISPER_DEVICE", "cpu")
WHISPER_COMPUTE = os.getenv("WHISPER_COMPUTE", "int8")
WHISPER_CACHE = os.getenv("WHISPER_CACHE", "/data/models/whisper")
TRANSCRIPT_MAX_SEGMENTS = int(os.getenv("TRANSCRIPT_MAX_SEGMENTS", "1200"))

# ---------------------------------------------------------------- embeddings
ENABLE_EMBEDDINGS = os.getenv("ENABLE_EMBEDDINGS", "1") == "1"
EMBED_BASE_URL = os.getenv("EMBED_BASE_URL", "")          # blank = reuse LLM_BASE_URL
EMBED_MODEL = os.getenv("EMBED_MODEL", "text-embedding-qwen")
EMBED_BATCH = int(os.getenv("EMBED_BATCH", "16"))
EMBED_MAX_CHARS = int(os.getenv("EMBED_MAX_CHARS", "4000"))


# ---------------------------------------------------------------------- oauth
# Set to 0 only for local development. With it on, /mcp requires a bearer token
# issued by this server, which is also what makes the public hostname safe.
OAUTH_REQUIRED = os.getenv("OAUTH_REQUIRED", "1") == "1"
# Auto approve the authorisation step. The client still has to be registered and
# still gets a real, audience bound, expiring token, but there is no human
# approval page. Set to 0 to reinstate the passphrase gate.
OAUTH_AUTO_APPROVE = os.getenv("OAUTH_AUTO_APPROVE", "1") == "1"
