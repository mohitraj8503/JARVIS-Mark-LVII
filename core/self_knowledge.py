"""core/self_knowledge.py — Live self-knowledge from SkillRegistry and integrations."""

from __future__ import annotations

from typing import Any

from core import integrations
from core.skills import SkillRegistry


def describe_capabilities(
    registry: SkillRegistry | None = None,
    connector_ids: tuple[str, ...] = ("google_drive", "gmail", "calendar", "whatsapp"),
) -> str:
    reg = registry or SkillRegistry()
    lines: list[str] = ["**Installed Skills:**"]
    for name, sk in reg.skills.items():
        status = "enabled" if sk.enabled else "disabled"
        lines.append(f"- `{name}` ({status}): {sk.description}")

    lines.append("\n**Integrations:**")
    for cid in connector_ids:
        st: dict[str, Any] = integrations.get_status(cid)
        state = st.get("state", "Not Configured")
        detail = st.get("detail") or st.get("error") or ""
        fix = "" if state == integrations.STATE_CONNECTED else " — Configure in Settings → Integrations."
        lines.append(f"- `{cid}`: {state}{f' ({detail})' if detail else ''}{fix}")
    return "\n".join(lines)


def check_connector_status(connector_id: str) -> str:
    st = integrations.get_status(connector_id)
    state = st.get("state", "Not Configured")
    if state == integrations.STATE_CONNECTED:
        return f"{connector_id} is Connected ({st.get('account') or 'verified'})."
    return f"{connector_id} is {state}. {st.get('detail') or 'Open Settings → Integrations to configure it.'}"
