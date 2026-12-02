"""Regenerate this repo's copy of the published agent skill (skills/clichefactory-api/).

    uv run python scripts/render_agent_docs.py

tests/test_agent_docs.py fails while the copy differs from what the sources
in clichefactory/agent_docs/ render.
"""

from __future__ import annotations

from pathlib import Path

from clichefactory.agent_docs import SKILL_NAME, write_skill

ROOT = Path(__file__).resolve().parents[1]
SKILL_DIR = ROOT / "skills" / SKILL_NAME
HOW = "uv run python scripts/render_agent_docs.py (clichefactory-sdk)"


def main() -> None:
    for path in write_skill(SKILL_DIR, notice=HOW):
        print(path.relative_to(ROOT))


if __name__ == "__main__":
    main()
