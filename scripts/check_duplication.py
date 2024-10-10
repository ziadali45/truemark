"""Measure duplicated lines and repeated blocks in the Python sources.

Reports exact duplicate-line percentage (raw and filtered) and the number
of repeated 6-line blocks. Exits 1 when a ceiling is exceeded; ceilings in
CI only ever ratchet down.
"""

import argparse
import collections
import pathlib
import sys


def significant_lines(path: pathlib.Path) -> list[str]:
    lines: list[str] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        lines.append(line)
    return lines


def is_filtered(line: str) -> bool:
    """Lines whose repetition is structural, not copied logic."""
    return (
        line.startswith(("import ", "from ", ")", "]", "}", '"""'))
        or line in {"else:", "try:", "return None", "pass"}
        or len(line) < 12
    )


def measure(roots: list[pathlib.Path]) -> dict[str, float]:
    per_file: dict[pathlib.Path, list[str]] = {}
    for root in roots:
        for path in sorted(root.rglob("*.py")):
            per_file[path] = significant_lines(path)
    all_lines = [line for lines in per_file.values() for line in lines]
    counts = collections.Counter(all_lines)
    duplicated = sum(count - 1 for count in counts.values() if count > 1)
    filtered = [line for line in all_lines if not is_filtered(line)]
    filtered_counts = collections.Counter(filtered)
    filtered_duplicated = sum(count - 1 for count in filtered_counts.values() if count > 1)
    blocks: collections.Counter[tuple[str, ...]] = collections.Counter()
    for lines in per_file.values():
        for index in range(len(lines) - 5):
            blocks[tuple(lines[index : index + 6])] += 1
    repeated_blocks = sum(1 for count in blocks.values() if count > 1)
    return {
        "lines": float(len(all_lines)),
        "duplicate_pct_raw": 100.0 * duplicated / max(len(all_lines), 1),
        "duplicate_pct_filtered": 100.0 * filtered_duplicated / max(len(filtered), 1),
        "repeated_6line_blocks": float(repeated_blocks),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    # Ceilings sit just above the measured level and only ratchet down.
    parser.add_argument("--max-filtered-pct", type=float, default=29.0)
    parser.add_argument("--max-blocks", type=int, default=115)
    parser.add_argument("roots", nargs="*", default=["src", "tests"])
    args = parser.parse_args()
    result = measure([pathlib.Path(root) for root in args.roots])
    print(
        f"lines={result['lines']:.0f} "
        f"duplicate_raw={result['duplicate_pct_raw']:.2f}% "
        f"duplicate_filtered={result['duplicate_pct_filtered']:.2f}% "
        f"repeated_6line_blocks={result['repeated_6line_blocks']:.0f}"
    )
    if result["duplicate_pct_filtered"] > args.max_filtered_pct:
        print("duplication ceiling exceeded (filtered %)", file=sys.stderr)
        return 1
    if result["repeated_6line_blocks"] > args.max_blocks:
        print("duplication ceiling exceeded (repeated blocks)", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
