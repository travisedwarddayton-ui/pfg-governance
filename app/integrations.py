"""Integrations registry.

Every system PFG actually runs, taken from the IT service synthesis and the
directorate audits, not from a generic connector catalogue. Each row declares
the LangGraph extraction node that will pull from it, so a connector is built by
adding a node and flipping a status, never by editing the pipeline.

Statuses:
  available   an extractor exists and can be enabled
  planned     the target is registered, the extractor is not written yet
  manual      no API path; the route is upload, which works today

`extraction_mode` records HOW a system will be read, and it matters
commercially, because effort varies by an order of magnitude between them:
  direct      a database we can attach to
  api         a REST or GraphQL API with an extractor to write
  on_premise  behind a firewall, no inbound path, needs an export drop
  upload      no programmatic route, the file arrives through the UI
"""
from __future__ import annotations

from typing import Any

from . import db

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS integrations (
    integration_id  VARCHAR PRIMARY KEY,
    name            VARCHAR,
    vendor          VARCHAR,
    category        VARCHAR,
    status          VARCHAR,
    extraction_mode VARCHAR,
    auth_type       VARCHAR,
    graph_node      VARCHAR,
    notes           VARCHAR,
    enabled         BOOLEAN
);
"""

# (id, name, vendor, category, extraction_mode, auth, graph_node, notes)
SEED: list[tuple[str, ...]] = [
    # Microsoft estate
    ("m365_sharepoint", "SharePoint", "Microsoft", "Content", "api", "OAuth2 (Graph)",
     "extract_sharepoint", "Contracts, training agreements, correspondence. Largest text volume."),
    ("m365_outlook", "Outlook", "Microsoft", "Communication", "api", "OAuth2 (Graph)",
     "extract_outlook", "Mailboxes. High personal data density, classify before promotion."),
    ("m365_teams", "Teams", "Microsoft", "Communication", "api", "OAuth2 (Graph)",
     "extract_teams", "Channel messages and meeting recordings."),
    ("m365_onedrive", "OneDrive", "Microsoft", "Content", "api", "OAuth2 (Graph)",
     "extract_onedrive", "Personal drives. Shadow spreadsheets live here."),
    ("powerbi", "Power BI", "Microsoft", "Analytics", "api", "OAuth2",
     "extract_powerbi", "Currently the substitute for a warehouse. Datasets and reports."),
    ("copilot365", "Microsoft Copilot", "Microsoft", "AI", "api", "OAuth2",
     "extract_copilot_usage", "Usage telemetry for the AI register."),

    # CRM and marketing
    ("salesforce_sales", "Salesforce Sales Cloud", "Salesforce", "CRM", "api", "OAuth2 + Bulk API",
     "extract_salesforce", "Per query API limits make real time impossible. Bulk export job."),
    ("salesforce_mc", "Salesforce Marketing Cloud", "Salesforce", "Marketing", "api", "OAuth2",
     "extract_marketing_cloud", "Deployment in progress. Email Studio, Journey Builder, Pardot."),
    ("ga4", "Google Analytics 4", "Google", "Analytics", "api", "OAuth2 / service account",
     "extract_ga4", "Governed aggregates, not the raw BigQuery event export."),
    ("google_ads", "Google Ads", "Google", "Advertising", "api", "OAuth2",
     "extract_google_ads", "Spend, impressions, CTR, CPA by campaign."),
    ("meta_ads", "Meta Ads", "Meta", "Advertising", "api", "OAuth2",
     "extract_meta_ads", "Facebook and Instagram. Advantage+ campaigns."),
    ("linkedin_ads", "LinkedIn Ads", "LinkedIn", "Advertising", "api", "OAuth2",
     "extract_linkedin_ads", "B2B acquisition for club and instructor targeting."),

    # Finance, ERP, HR
    ("sage100c", "Sage 100c", "Sage", "Finance", "on_premise", "Windows / RDS",
     "extract_sage_export", "Hosted internally with a stated cryptovirus risk. Export drop only, nothing dials in."),
    ("silae", "Silae", "Silae", "Payroll", "api", "API key",
     "extract_silae", "Payroll. Special category risk, expect a deny or hold rule."),
    ("zoho_books", "Zoho Books", "Zoho", "Finance", "api", "OAuth2",
     "extract_zoho", "Used alongside Eventmaker for Fitex."),

    # Training and operations
    ("digiforma", "Digiforma", "Digiforma", "Training", "api", "API key",
     "extract_digiforma", "Trainee records, attendance, evaluations. Qualiopi evidence."),
    ("wrike", "Wrike", "Wrike", "Project", "api", "OAuth2",
     "extract_wrike", "Campaign plans, briefs, assignment and workload. Holds production timestamps."),
    ("eventmaker", "Eventmaker", "Eventmaker", "Events", "api", "API key",
     "extract_eventmaker", "Fitex event registrations."),
    ("notion", "Notion", "Notion", "Content", "api", "Internal integration token",
     "extract_notion", "Workspace pages and attachments."),

    # Creative and media
    ("adobe_cc", "Adobe Creative Cloud", "Adobe", "Creative", "api", "OAuth2",
     "extract_adobe", "Asset metadata and version history. Source files stay in place."),
    ("figma", "Figma", "Figma", "Creative", "api", "Personal access token",
     "extract_figma", "Design system, components, the charter as built."),
    ("vimeo_ott", "Vimeo OTT", "Vimeo", "Media", "api", "OAuth2",
     "extract_vimeo", "Video library. Metadata and transcripts only, never source files."),
    ("frameio", "Frame.io", "Adobe", "Media", "api", "OAuth2",
     "extract_frameio", "Post production review and approvals."),
    ("youtube", "YouTube", "Google", "Media", "api", "OAuth2",
     "extract_youtube", "Public channel performance."),

    # Web and mail
    ("wordpress", "WordPress sites", "WordPress", "Web", "direct", "MySQL credentials",
     "extract_wordpress", "O2Switch and Ionos. The only genuine direct database attach in the estate."),
    ("gmail", "Gmail", "Google", "Communication", "api", "OAuth2",
     "extract_gmail", "Where Google Workspace is used alongside M365."),

    # Security and AI
    ("sentinelone", "SentinelOne", "SentinelOne", "Security", "api", "API token",
     "extract_sentinelone", "EDR telemetry for the security posture view."),
    ("n8n", "n8n", "n8n", "Automation", "api", "API key",
     "extract_n8n", "Existing SEO, email triage and support agents."),
    ("claude_usage", "Claude", "Anthropic", "AI", "api", "Admin API",
     "extract_claude_usage", "Seat and usage telemetry for the AI register."),
    ("chatgpt_usage", "ChatGPT", "OpenAI", "AI", "api", "Admin API",
     "extract_chatgpt_usage", "Compliance workstream: personal accounts are the named Pareto defect."),

    # Manual
    ("hbx3", "HBX 3.0", "PFG", "Internal app", "upload", "n/a",
     "", "Internal application. Upload route until an API is exposed."),
    ("myplanet", "MY PFG app", "PFG", "Internal app", "upload", "n/a",
     "", "Member application. Upload route."),
]


def ensure_schema() -> None:
    db.execute(SCHEMA_SQL.strip())
    have = {r["integration_id"] for r in db.q("SELECT integration_id FROM integrations")}
    for row in SEED:
        iid, name, vendor, cat, mode, auth, node, notes = row
        if iid in have:
            continue
        status = "manual" if mode == "upload" else "planned"
        db.execute("INSERT INTO integrations VALUES (?,?,?,?,?,?,?,?,?,?)",
                   [iid, name, vendor, cat, status, mode, auth, node, notes, False])


def listing() -> list[dict[str, Any]]:
    ensure_schema()
    return db.q("""SELECT * FROM integrations
                   ORDER BY category, name""")


def set_enabled(integration_id: str, enabled: bool, actor: str = "admin") -> dict[str, Any]:
    ensure_schema()
    rows = db.q("SELECT name, status FROM integrations WHERE integration_id = ?",
                [integration_id])
    if not rows:
        return {"ok": False, "error": "unknown integration"}
    if rows[0]["status"] == "planned" and enabled:
        db.audit("integration.request", actor, None,
                 {"integration": integration_id, "name": rows[0]["name"]})
        return {"ok": False, "requested": True,
                "error": f"{rows[0]['name']}: extractor not built yet. Request logged."}
    db.execute("UPDATE integrations SET enabled = ? WHERE integration_id = ?",
               [bool(enabled), integration_id])
    db.audit("integration." + ("enable" if enabled else "disable"), actor, None,
             {"integration": integration_id, "name": rows[0]["name"]})
    return {"ok": True, "integration_id": integration_id, "enabled": bool(enabled)}


def summary() -> dict[str, Any]:
    rows = listing()
    return {"total": len(rows),
            "by_status": {s: sum(1 for r in rows if r["status"] == s)
                          for s in {r["status"] for r in rows}},
            "by_mode": {m: sum(1 for r in rows if r["extraction_mode"] == m)
                        for m in {r["extraction_mode"] for r in rows}},
            "enabled": sum(1 for r in rows if r["enabled"])}
