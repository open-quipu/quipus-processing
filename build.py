#!/usr/bin/env python3
"""Build the Small, Medium, and Large Open Quipu research editions."""

import argparse
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from decimal import Decimal, InvalidOperation
from pathlib import Path
from tempfile import TemporaryDirectory

from editions import CORD_QUERY, QUIPU_QUERY, build_large, build_small, export_csv, file_digest


ROOT = Path(__file__).resolve().parent
SOURCES = {
    "okr": ("khipu.db", "607913034a0f478c5c792025d0c3cab8a9a8f05223ed6bc9c2990122a8c1c4db"),
    "as1_as9": (
        "KH0002_0010/AS1-AS9.db",
        "2e0c6197a5946563800aac356b813153fc10f24ae24091f93fd1d077a77b1ceb",
    ),
}
REGISTRY = ("okr-kh-numbers.csv", "d0453883762b2511f72bf48672a7c018084d67d59fe12a4a11bc3ab6b9708e5e")


def open_readonly(path):
    return sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)


def check_source(path, expected_digest):
    if file_digest(path) != expected_digest:
        raise ValueError(f"SHA-256 does not match OKR 2.1.0: {path}")


def read_curation(path):
    with closing(open_readonly(path)) as db:
        inventory = db.execute("SELECT * FROM inventory ORDER BY quipu_id").fetchall()
        mappings = {
            (source, source_khipu): (code, sheet)
            for source, source_khipu, code, sheet in db.execute("SELECT * FROM source_record")
        }
        parents = dict(db.execute("SELECT cord_id, parent_cord_id FROM curated_cord"))
        knots = defaultdict(set)
        for cord, knot in db.execute("SELECT cord_id, okr_knot_id FROM accepted_knot"):
            knots[cord].add(knot)
        colors = defaultdict(list)
        for cord, color in db.execute(
            "SELECT cord_id, expression FROM accepted_color ORDER BY cord_id, interval_index"
        ):
            colors[cord].append(color)
    return inventory, mappings, parents, knots, colors


def read_okr(directory, mappings):
    cords = {}
    knots = defaultdict(dict)
    color_counts = Counter()
    for source, (filename, digest) in SOURCES.items():
        path = directory / filename
        check_source(path, digest)
        with closing(open_readonly(path)) as db:
            records = db.execute("""
                SELECT c.KHIPU_ID, c.CORD_ID, c.CORD_ORDINAL, c.CORD_LEVEL,
                       c.CORD_CLASSIFICATION, c.CLUSTER_ID, g.SPACING
                FROM cord AS c LEFT JOIN cord_cluster AS g ON g.CLUSTER_ID = c.CLUSTER_ID
                ORDER BY c.CORD_ID
            """)
            for khipu, cord, order, level, classification, group, spacing in records:
                key = (source, khipu)
                if key in mappings:
                    uid = f"{source}:cord:{cord}"
                    classification = (classification or "").strip() or None
                    cords[uid] = (*mappings[key], order, level, classification, group, spacing)
            for cord, knot, contribution in db.execute("SELECT CORD_ID, KNOT_ID, knot_value_type FROM knot"):
                uid = f"{source}:cord:{cord}"
                if uid in cords:
                    if knot in knots[uid]:
                        raise ValueError(f"Duplicate knot ID {knot} for {uid}")
                    knots[uid][knot] = contribution
            for cord, count in db.execute("""
                SELECT CORD_ID, COUNT(*) FROM ascher_cord_color
                WHERE PCORD_FLAG = 0 GROUP BY CORD_ID
            """):
                color_counts[f"{source}:cord:{cord}"] = count
    return cords, knots, color_counts


def summarize_value(knots, accepted_ids):
    if not knots:
        return None, "no_knots"
    if knots.keys() != accepted_ids:
        return None, "omitted_knots"
    total = 0
    for value in knots.values():
        try:
            number = Decimal(str(value))
        except InvalidOperation:
            return None, "invalid_contribution"
        if not number.is_finite() or number <= 0 or number != number.to_integral_value():
            return None, "invalid_contribution"
        total += int(number)
    return total, "available"


def summarize_color(expressions, source_count):
    codes = " | ".join(dict.fromkeys(code for code in expressions if code)) or None
    if len(expressions) != source_count or not all(expressions):
        return codes, "partial"
    return codes, "complete" if expressions else "absent"


def build(okr, curation, output):
    check_source(okr / REGISTRY[0], REGISTRY[1])
    inventory, mappings, parents, accepted_knots, accepted_colors = read_curation(curation)
    cords, raw_knots, raw_color_counts = read_okr(okr, mappings)
    if cords.keys() != parents.keys():
        raise ValueError("The cord IDs selected from OKR do not match the curation snapshot")
    if any(parent and cords[parent][:2] != cords[uid][:2] for uid, parent in parents.items()):
        raise ValueError("A parent cord belongs to a different quipu or sheet")

    def cord_rows():
        for uid, (code, sheet, order, level, classification, group, spacing) in sorted(cords.items()):
            knots = raw_knots[uid]
            if not accepted_knots[uid] <= knots.keys():
                raise ValueError(f"Curation references an unknown knot for {uid}")
            value, value_state = summarize_value(knots, accepted_knots[uid])
            color, color_state = summarize_color(accepted_colors[uid], raw_color_counts[uid])
            yield (
                uid, code, sheet, order, value, color, value_state, color_state,
                level, parents[uid], classification, group, spacing,
            )

    output.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output) as staging:
        staging = Path(staging)
        medium = staging / "medium"
        medium.mkdir()
        database = medium / "quipus.sqlite"
        with closing(sqlite3.connect(database)) as db:
            db.execute("PRAGMA foreign_keys = ON")
            db.executescript((ROOT / "schema.sql").read_text(encoding="utf-8"))
            with db:
                db.executemany("INSERT INTO quipu VALUES (?, ?, ?, ?, ?, ?)", inventory)
                db.executemany("INSERT INTO cord VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", cord_rows())
                if db.execute("PRAGMA foreign_key_check").fetchone() is not None:
                    raise ValueError("Foreign-key validation failed")
            if db.execute("PRAGMA integrity_check").fetchone() != ("ok",):
                raise ValueError("SQLite integrity validation failed")
            export_csv(db, CORD_QUERY, medium / "cords.csv")
            export_csv(db, QUIPU_QUERY, medium / "quipus.csv")
            small_count = build_small(db, staging / "small")
            build_large(db, staging / "large", okr, SOURCES, REGISTRY, curation)
        artifacts = sorted(path for path in staging.rglob("*") if path.is_file())
        checksums = staging / "SHA256SUMS"
        checksums.write_text(
            "".join(f"{file_digest(path)}  {path.relative_to(staging).as_posix()}\n" for path in artifacts),
            encoding="utf-8",
        )
        for path in [*artifacts, checksums]:
            destination = output / path.relative_to(staging)
            destination.parent.mkdir(parents=True, exist_ok=True)
            path.replace(destination)
    print(f"Small: {small_count:,} level-one cords. Medium: {len(inventory):,} quipus, {len(cords):,} cords.")
    print(f"Large: Medium plus complete upstream SQLite tables and the KH registry. Output: {output}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--okr-dir", type=Path, required=True, help="OKR 2.1.0 data/ directory")
    parser.add_argument("--curation", type=Path, default=ROOT / "inputs" / "curation.sqlite")
    parser.add_argument("--output", type=Path, default=ROOT / "dist")
    args = parser.parse_args()
    build(args.okr_dir, args.curation, args.output)
