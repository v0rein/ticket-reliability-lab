import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "check_docs.py"


def run_check(root: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), "--root", str(root)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )


def test_docs_link_checker_passes_valid_links(tmp_path: Path) -> None:
    (tmp_path / "docs").mkdir()
    (tmp_path / "reports").mkdir()
    (tmp_path / "AGENTS.md").write_text("[guide](docs/guide.md)\n", encoding="utf-8")
    (tmp_path / "README.md").write_text(
        '[external](https://example.com) [anchor](#start) [image](docs/pic.svg "title")\n'
        "```md\n[fenced](missing.md)\n```\n",
        encoding="utf-8",
    )
    (tmp_path / "docs" / "guide.md").write_text("[readme](../README.md)\n", encoding="utf-8")
    (tmp_path / "docs" / "pic.svg").write_text("<svg/>", encoding="utf-8")
    (tmp_path / "reports" / "notes.md").write_text("[guide](../docs/guide.md)\n", encoding="utf-8")

    result = run_check(tmp_path)

    assert result.returncode == 0, result.stderr
    assert "Checked 4 local Markdown links: OK" in result.stdout


def test_docs_link_checker_reports_missing_target(tmp_path: Path) -> None:
    (tmp_path / "README.md").write_text("[missing](docs/nope.md)\n", encoding="utf-8")

    result = run_check(tmp_path)

    assert result.returncode == 1
    assert "README.md: docs/nope.md" in result.stderr
