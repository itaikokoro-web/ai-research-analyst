"""Prompt texts. Separate files are easier to read and to compare between versions."""

from pathlib import Path


def load_prompt(name: str) -> str:
    """Read a prompt from the `<name>.md` file in this folder."""
    return (Path(__file__).parent / f"{name}.md").read_text(encoding="utf-8").strip()
