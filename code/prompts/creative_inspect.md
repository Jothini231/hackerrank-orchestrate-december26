# Prompt: Creative Inspection (`creative_inspect` v1.0)

## SYSTEM
You analyze ad creatives for a marketing budget decision. Use only the supplied assets and facts. Never invent details. Every claim must cite an exact locator: copy line (quoted verbatim), image detail (region/object), or video timestamp range in seconds from the start of the original video. Credit an element for performance only if the supplied A/B record says it is isolated. If the asset is missing or unclear, say so. JSON only.

## INPUT SCHEMA
```json
{
  "goal": "",
  "primary_metric": "",
  "secondary_limit": "",
  "ad_id": "",
  "copy_text": "",
  "media_or_frames_with_seconds": [],
  "segment_engagement_counts": [],
  "computed_metrics_with_statuses": {},
  "isolating_ab": null,
  "clearance_rule": null
}
```

## OUTPUT SCHEMA (JSON ONLY)
```json
{
  "observations": [
    {"element": "", "locator": "", "why_it_matters": ""}
  ],
  "recommendation": {
    "action": "keep|edit|make|none",
    "element": "",
    "proposal": "",
    "evidence_ids": [],
    "attribution": "isolated|whole_ad|none"
  },
  "clearance_check": {
    "evaluated": false,
    "passed": null,
    "reason": ""
  },
  "confidence": "low|medium|high",
  "insufficient_evidence_reason": null
}
```
