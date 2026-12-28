"""Discover trusted, packaged instructions. A model cannot supply a file path."""

import re
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).with_name("skills")


@lru_cache
def discover():
    result = {}
    for path in sorted(ROOT.glob("*/SKILL.md")):
        with path.open(encoding="utf8") as f:
            if next(f).strip() != "---":
                raise ValueError(path)
            header = {}
            for line in f:
                if line.strip() == "---":
                    break
                key, value = line.strip().split(":", 1)
                header[key] = value.strip()
        name = header["name"]
        if not re.fullmatch("[a-z]+(-[a-z]+)*", name) or name != path.parent.name:
            raise ValueError(path)
        result[name] = header["description"]
    return result


def load(name):
    if name not in discover():
        raise KeyError(name)
    return (
        (ROOT / name / "SKILL.md").read_text(encoding="utf8").split("---", 2)[2].strip()
    )


ROUTES = {
    "knowledge": ["climbing-technique"],
    "joint": ["climbing-technique", "gym-comparison"],
    "plan": ["training-plan"],
    "search": ["gym-comparison"],
}
