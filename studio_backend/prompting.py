"""Separate creative generation text from project administration and QA.

The project Bible remains complete for planning, revision checks and review.
Only descriptive style and continuity may be inherited by a shot automatically.
"""
import json

CREATIVE_CONTEXT_FORMAT = "creative-v1"


def bible_context(bible):
    """Project only descriptive fields, before applying the character budget."""
    style = bible.get("style", "")
    continuity = bible.get("continuity", {})
    parts = [style] if isinstance(style, str) and style.strip() else []
    if isinstance(continuity, dict):
        parts.extend(value for value in continuity.values() if isinstance(value, str) and value.strip())
    return "\n".join(parts)[:8000]


def generation_context(spec):
    """Handle existing persisted jobs as well as newly projected context.

    Explicit caller-supplied generation context is already creative input.
    Old automatic snapshots may have been truncated mid-JSON: omit those
    rather than passing untrusted review or administrative prose to a model.
    """
    context = spec.get("context") or ""
    if not spec.get("context_from_bible") or spec.get("context_format") == CREATIVE_CONTEXT_FORMAT:
        return context
    try:
        bible = json.loads(context)
    except (ValueError, TypeError):
        return ""
    return bible_context(bible) if isinstance(bible, dict) else ""


def generation_prompt(spec):
    return "\n".join(filter(None, (spec["prompt"], generation_context(spec))))
