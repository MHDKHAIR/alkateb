"""Offline word error rate for a short Arabic read-aloud test."""

import argparse
import re
import unicodedata
from pathlib import Path


def words(text):
    # Remove the time and display name columns in a Kateb TXT download.
    text = re.sub(r"(?m)^\d\d:\d\d:\d\d  (?:[^\n]+?  )?", "", text.lstrip("\ufeff"))
    text = unicodedata.normalize("NFKC", text).casefold()
    text = re.sub(r"[\u0640\u064b-\u065f\u0670]", "", text)
    text = text.translate(str.maketrans("أإآٱ٠١٢٣٤٥٦٧٨٩", "اااا0123456789"))
    return re.findall(r"\w+", text)


def error_rate(reference, observed):
    if not reference:
        raise ValueError("Reference cannot be empty")
    row = list(range(len(observed) + 1))
    for i, expected in enumerate(reference, 1):
        previous, row = row, [i]
        for j, actual in enumerate(observed, 1):
            row.append(
                min(
                    previous[j] + 1, row[-1] + 1, previous[j - 1] + (expected != actual)
                )
            )
    return row[-1] / len(reference)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("transcript", type=Path)
    parser.add_argument("--reference", type=Path, default=Path("tests/read-aloud.txt"))
    args = parser.parse_args()
    expected = words(args.reference.read_text(encoding="utf-8-sig"))
    heard = words(args.transcript.read_text(encoding="utf-8-sig"))
    print(
        f"Normalized word error rate: {error_rate(expected, heard):.1%} ({len(expected)} reference words)"
    )
    print("Missing vocabulary:", " · ".join(sorted(set(expected) - set(heard))) or "—")
