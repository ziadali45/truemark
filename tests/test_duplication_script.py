import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_duplication_gate_passes_at_current_ceiling() -> None:
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "check_duplication.py")],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "duplicate_filtered=" in result.stdout
    assert "repeated_6line_blocks=" in result.stdout


def test_duplication_gate_fails_above_ceiling(tmp_path: Path) -> None:
    source = tmp_path / "sample.py"
    source.write_text("value = compute_something()\n" * 20, encoding="utf-8")
    result = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts" / "check_duplication.py"),
            "--max-filtered-pct",
            "1",
            str(tmp_path),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 1
    assert "ceiling exceeded" in result.stderr
