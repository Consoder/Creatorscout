"""Writes docs/API.md from the routes themselves:  python -m tests.routes"""
from pathlib import Path

from fastapi.routing import APIRoute

from app.routers import ask, auth, campaigns, community, creators, operations, outreach
from app.security import ROLES, current_user

NAMES = {"ask": "Helper", "auth": "People and sign-in", "campaigns": "Campaigns and jobs", "creators": "Writers", "outreach": "Letters and replies", "community": "Communities", "operations": "Home, numbers and settings"}


def who(dep) -> str:
    found = ""
    for d in dep.dependencies:
        cells = [c.cell_contents for c in (getattr(d.call, "__closure__", None) or ())]
        role = next((c for c in cells if c in ROLES), None) if all(isinstance(c, (str, int, float, type(None))) for c in cells) else None
        found = role or who(d) or ("viewer" if d.call is current_user else "") or found
        if role:
            return role
    return found


def main():
    out = ["# API", "", "Every address starts with `/api`. Made from the code by `python -m tests.routes`. Running locally, try them at http://localhost:8000/api/docs.", "", "*Role* is the lowest one allowed. Errors are `{\"detail\": \"…\"}` in plain words.", ""]
    for mod in (auth, creators, campaigns, outreach, community, operations, ask):
        out += [f"## {NAMES[mod.__name__.split('.')[-1]]}", "", "| | Address | Role | |", "|---|---|---|---|"]
        for r in mod.router.routes:
            if isinstance(r, APIRoute):
                text = (r.endpoint.__doc__ or "").strip().split("\n")[0]
                out.append(f"| {', '.join(sorted(r.methods))} | `{r.path}` | {who(r.dependant) or 'anyone'} | {text} |")
        out.append("")
    (Path(__file__).parents[2] / "docs" / "API.md").write_text("\n".join(out), encoding="utf-8")


if __name__ == "__main__":
    main()
