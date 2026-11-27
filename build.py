#!/usr/bin/env python3
"""Build the simplified SQLite dataset and its cord CSV from OKR 2.1.0."""

import argparse
import csv
import json
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory


ROOT = Path(__file__).resolve().parent
SOURCES = {
    "okr": ("khipu.db", "607913034a0f478c5c792025d0c3cab8a9a8f05223ed6bc9c2990122a8c1c4db"),
    "as1_as9": (
        "KH0002_0010/AS1-AS9.db",
        "2e0c6197a5946563800aac356b813153fc10f24ae24091f93fd1d077a77b1ceb",
    ),
}
CSV_QUERY = """
    SELECT * FROM cuerda
    ORDER BY codigo_qu, indice_ficha, nivel_okr, id_cuerda_padre, orden_registrado, id_cuerda
"""


def open_readonly(path):
    return sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)


def check_source(path, expected_digest):
    digest = sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    if digest.hexdigest() != expected_digest:
        raise ValueError(f"SHA-256 does not match OKR 2.1.0: {path}")


def read_curation(path):
    with closing(open_readonly(path)) as db:
        inventory = db.execute("SELECT * FROM inventario ORDER BY codigo_qu").fetchall()
        mappings = {
            (source, source_khipu): (code, sheet)
            for source, source_khipu, code, sheet in db.execute("SELECT * FROM ficha")
        }
        parents = dict(db.execute("SELECT id_cuerda, id_cuerda_padre FROM cuerda_curada"))
        knots = defaultdict(set)
        for cord, knot in db.execute("SELECT id_cuerda, id_nudo_okr FROM nudo_aceptado"):
            knots[cord].add(knot)
        colors = defaultdict(list)
        for cord, color in db.execute(
            "SELECT id_cuerda, expresion FROM color_aceptado ORDER BY id_cuerda, ordinal"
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
        return None, "sin_nudos"
    if knots.keys() != accepted_ids:
        return None, "nudos_omitidos"
    total = 0
    for value in knots.values():
        try:
            number = Decimal(str(value))
        except InvalidOperation:
            return None, "contribucion_no_valida"
        if not number.is_finite() or number <= 0 or number != number.to_integral_value():
            return None, "contribucion_no_valida"
        total += int(number)
    return total, "disponible"


def summarize_color(expressions, source_count):
    codes = " | ".join(dict.fromkeys(code for code in expressions if code)) or None
    if len(expressions) != source_count or not all(expressions):
        return codes, "parcial"
    return codes, "completo" if expressions else "ausente"


def build(okr, curation, output):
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
        database = staging / "reto.sqlite"
        export = staging / "cuerda.csv"
        with closing(sqlite3.connect(database)) as db:
            db.execute("PRAGMA foreign_keys = ON")
            db.executescript((ROOT / "schema.sql").read_text(encoding="utf-8"))
            with db:
                db.executemany("INSERT INTO quipu VALUES (?, ?, ?, ?, ?, ?)", inventory)
                db.executemany("INSERT INTO cuerda VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", cord_rows())
                if db.execute("PRAGMA foreign_key_check").fetchone() is not None:
                    raise ValueError("Foreign-key validation failed")
            if db.execute("PRAGMA integrity_check").fetchone() != ("ok",):
                raise ValueError("SQLite integrity validation failed")
            query = db.execute(CSV_QUERY)
            with export.open("w", encoding="utf-8-sig", newline="") as stream:
                writer = csv.writer(stream)
                writer.writerow([column[0] for column in query.description])
                writer.writerows(query)
        database.replace(output / database.name)
        export.replace(output / export.name)
    print(f"{len(inventory):,} quipus, {len(cords):,} cords → {output}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--okr-dir", type=Path, required=True, help="OKR 2.1.0 data/ directory")
    parser.add_argument("--curation", type=Path, default=ROOT / "inputs" / "curation.sqlite")
    parser.add_argument("--output", type=Path, default=ROOT / "dist")
    args = parser.parse_args()
    build(args.okr_dir, args.curation, args.output)
