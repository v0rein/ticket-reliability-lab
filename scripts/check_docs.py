import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_ENTRIES = ("README.md", "AGENTS.md", "docs", "reports")
LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)(?:\s+(?:\"[^\"]*\"|'[^']*'))?\)")
SKIP_PREFIXES = ("http://", "https://", "mailto:", "#")


def markdown_files(root: Path) -> list[Path]:
    files: list[Path] = []
    for entry in DEFAULT_ENTRIES:
        path = root / entry
        if path.is_file():
            files.append(path)
        elif path.is_dir():
            files.extend(sorted(path.rglob("*.md")))
    return files


def local_links(markdown: str) -> list[str]:
    links: list[str] = []
    in_fence = False
    for line in markdown.splitlines():
        if line.lstrip().startswith(("```", "~~~")):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        for match in LINK.finditer(line):
            target = match.group(1).strip("<>")
            if target and not target.startswith(SKIP_PREFIXES):
                links.append(target)
    return links


def check_docs(root: Path) -> tuple[int, list[str]]:
    checked = 0
    missing: list[str] = []
    for markdown in markdown_files(root):
        for target in local_links(markdown.read_text(encoding="utf-8")):
            checked += 1
            path_part = target.split("#", 1)[0]
            if not (markdown.parent / path_part).resolve().exists():
                missing.append(f"{markdown.relative_to(root).as_posix()}: {target}")
    return checked, missing


def main() -> None:
    parser = argparse.ArgumentParser(description="Check relative Markdown links in documentation")
    parser.add_argument("--root", type=Path, default=ROOT)
    args = parser.parse_args()
    root: Path = args.root.resolve()
    checked, missing = check_docs(root)
    if missing:
        for item in missing:
            print(f"missing link target: {item}", file=sys.stderr)
        raise SystemExit(1)
    print(f"Checked {checked} local Markdown links: OK")


if __name__ == "__main__":
    main()
