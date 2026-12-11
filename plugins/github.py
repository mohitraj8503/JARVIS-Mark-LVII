"""JARVIS plugin — GitHub REST API integration (repos, issues, confirmed issue creation)."""

from __future__ import annotations

from core import confirm, connectors, integrations, outcome


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters or {}
        action = str(p.get("action") or "status").strip().lower()
        repo = str(p.get("repo") or "").strip()
        title = str(p.get("title") or "").strip()
        body = str(p.get("body") or "").strip()
        limit = int(p.get("limit") or 10)

        if action == "status":
            st = integrations.get_status("github")
            return f"GitHub status: {st['state']}. {st.get('detail') or st.get('error') or ''}".strip()

        st = integrations.get_status("github")
        if st["state"] == integrations.STATE_NOT_CONFIGURED:
            return outcome.failed("github", "GitHub is Not Configured — add a Personal Access Token in Settings → Integrations → GitHub.")

        if action == "list_repos":
            repos = connectors.github_list_repos(limit=limit)
            out = "GitHub repositories:\n" + "\n".join(
                f"- {r['full_name']} ({'private' if r['private'] else 'public'})" for r in repos
            )
            if player is not None:
                try:
                    player.show_content("GitHub Repositories", out)
                except Exception:
                    pass
            return f"Found {len(repos)} GitHub repository(ies)."

        if action == "list_issues":
            issues = connectors.github_list_issues(repo=repo, limit=limit)
            if not issues:
                return "No open issues found."
            out = "Open GitHub issues:\n" + "\n".join(f"- #{i['number']} {i['title']}" for i in issues)
            if player is not None:
                try:
                    player.show_content("GitHub Issues", out)
                except Exception:
                    pass
            return f"Found {len(issues)} open issue(s)."

        if action == "create_issue":
            if not title:
                return outcome.failed("github", "Issue title is required.")

            def _do_create() -> str:
                try:
                    res = connectors.github_create_issue(repo=repo, title=title, body=body)
                    return outcome.done("github", number=res.get("number"), url=res.get("html_url", ""), verified=True)
                except Exception as exc:
                    return outcome.failed("github", f"GitHub issue create failed: {exc}")

            if confirm.pending_title():
                return outcome.ask("github", "another confirmation is waiting on screen")
            return confirm.request(
                key="github",
                title=f"Create GitHub issue: {title}",
                detail=f"Repo: {repo or '(default)'}\nTitle: {title}\nBody: {body[:180]}",
                run=_do_create,
            )

        return outcome.failed("github", f"Unknown GitHub action: {action}")
    except Exception as exc:
        return outcome.failed("github", f"GitHub error: {exc}")


PLUGIN = {
    "name": "github",
    "description": "List GitHub repositories and open issues, or create a confirmed GitHub issue.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "enum": ["status", "list_repos", "list_issues", "create_issue"]},
            "repo": {"type": "STRING", "description": "Repository in 'owner/repo' format."},
            "title": {"type": "STRING", "description": "Issue title for create_issue."},
            "body": {"type": "STRING", "description": "Issue body for create_issue."},
            "limit": {"type": "INTEGER", "description": "Max repos or issues to list."},
        },
        "required": ["action"],
    },
    "tier": "extra",
    "brief": "List repos/issues and create confirmed GitHub issues.",
}

PLUGIN_SETTINGS = {
    "namespace": "github",
    "title": "GitHub",
    "fields": [
        {"key": "default_repo", "type": "text", "label": "Default Repository (owner/repo)"},
    ],
    "action": {
        "label": "Test GitHub Connection",
        "run": lambda _vals: (
            (res := integrations.test_connection("github"))["connected"],
            res.get("error") or res.get("detail") or res["state"],
        ),
    },
}
