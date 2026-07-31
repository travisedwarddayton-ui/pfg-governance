#!/usr/bin/env bash
set -euo pipefail
mkdir -p /data/minio /data/duckdb /data/tmp
echo "PFG AI Governance"
echo "  UI            http://localhost:8080"
echo "  MCP endpoint  http://localhost:8080/mcp"
echo "  MinIO console http://localhost:9001"
echo "  local model   ${LLM_BASE_URL}  (${LLM_MODEL})"
exec supervisord -c /etc/supervisor/conf.d/pfg.conf
