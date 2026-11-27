"""Build the beginner and source-level editions from the canonical research tables."""

import csv
import sqlite3
from contextlib import closing
from hashlib import sha256


CORD_QUERY = """
    SELECT * FROM cord
    ORDER BY quipu_id, record_index, okr_level, parent_cord_id, recorded_order, cord_id
"""
QUIPU_QUERY = "SELECT * FROM quipu ORDER BY quipu_id"
REGISTRY_COLUMNS = (
    "OKR Number", "Other Names", "Collection / Location", "City / State",
    "Country", "Collection Number", "Comments", "KH Issue Date",
)


def file_digest(path):
    digest = sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def export_csv(db, query, path):
    rows = db.execute(query)
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow([column[0] for column in rows.description])
        writer.writerows(rows)


def build_small(medium, destination):
    destination.mkdir()
    rows = medium.execute("""
        SELECT c.cord_id, c.quipu_id,
               json_extract(q.okr_ids, '$[' || (c.record_index - 1) || ']'),
               c.recorded_order, c.total_value, c.color_pattern
        FROM cord AS c JOIN quipu AS q USING (quipu_id)
        WHERE c.okr_level = 1
    """)
    with closing(sqlite3.connect(destination / "quipus.sqlite")) as db:
        with db:
            db.execute("""
                CREATE TABLE cord (
                    cord_id TEXT NOT NULL PRIMARY KEY,
                    quipu_id TEXT NOT NULL,
                    okr_id TEXT NOT NULL,
                    recorded_order INTEGER,
                    total_value INTEGER,
                    color_pattern TEXT
                )
            """)
            db.executemany("INSERT INTO cord VALUES (?, ?, ?, ?, ?, ?)", rows)
            db.execute("CREATE INDEX cord_by_quipu ON cord(quipu_id, okr_id, recorded_order, cord_id)")
        export_csv(
            db, "SELECT * FROM cord ORDER BY quipu_id, okr_id, recorded_order, cord_id",
            destination / "cords.csv",
        )
        return db.execute("SELECT COUNT(*) FROM cord").fetchone()[0]


def quote(identifier):
    return '"' + identifier.replace('"', '""') + '"'


def copy_source_tables(db, path, namespace):
    db.execute("ATTACH DATABASE ? AS upstream", (path.resolve().as_uri() + "?mode=ro",))
    tables = [name for name, in db.execute("""
        SELECT name FROM upstream.sqlite_schema
        WHERE type = 'table' AND name NOT GLOB 'sqlite_*' ORDER BY name
    """)]
    output = []
    with db:
        for table in tables:
            source = f"upstream.{quote(table)}"
            target = f"{namespace}_{table}"
            db.execute(f"CREATE TABLE {quote(target)} AS SELECT * FROM {source} ORDER BY rowid")
            source_count = db.execute(f"SELECT COUNT(*) FROM {source}").fetchone()[0]
            output_count = db.execute(f"SELECT COUNT(*) FROM {quote(target)}").fetchone()[0]
            if source_count != output_count:
                raise ValueError(f"Source row count mismatch for {target}")
            output.append(target)
    db.execute("DETACH DATABASE upstream")
    return output


def import_registry(db, path):
    db.execute("""
        CREATE TABLE okr_registry (
            okr_id TEXT, other_names TEXT, collection_location TEXT, city_state TEXT,
            country TEXT, collection_number TEXT, comments TEXT, kh_issue_date TEXT
        )
    """)
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = csv.reader(stream)
        if tuple(next(rows)) != REGISTRY_COLUMNS:
            raise ValueError("Unexpected OKR registry columns")
        db.executemany("INSERT INTO okr_registry VALUES (?, ?, ?, ?, ?, ?, ?, ?)", rows)


def build_large(medium, destination, okr_dir, sources, registry, curation):
    destination.mkdir()
    csv_dir = destination / "csv"
    csv_dir.mkdir()
    with closing(sqlite3.connect(destination / "quipus.sqlite", uri=True)) as db:
        medium.backup(db)
        tables = []
        for namespace, (filename, _) in sources.items():
            tables.extend(copy_source_tables(db, okr_dir / filename, namespace))
        db.execute("ATTACH DATABASE ? AS curation", (curation.resolve().as_uri() + "?mode=ro",))
        with db:
            db.execute("""
                CREATE TABLE source_manifest (
                    source TEXT NOT NULL PRIMARY KEY, source_path TEXT NOT NULL, sha256 TEXT NOT NULL
                )
            """)
            db.executemany(
                "INSERT INTO source_manifest VALUES (?, ?, ?)",
                [(namespace, *details) for namespace, details in sources.items()] + [("registry", *registry)],
            )
            db.execute("""
                CREATE TABLE source_record AS
                SELECT r.source, r.okr_quipu_id, r.quipu_id, r.record_index,
                       json_extract(q.okr_ids, '$[' || (r.record_index - 1) || ']') AS okr_id
                FROM curation.source_record AS r JOIN quipu AS q USING (quipu_id)
                ORDER BY r.source, r.okr_quipu_id
            """)
            db.execute("""
                CREATE TABLE accepted_knot AS SELECT * FROM curation.accepted_knot
                ORDER BY cord_id, okr_knot_id
            """)
            db.execute("""
                CREATE TABLE accepted_color AS SELECT * FROM curation.accepted_color
                ORDER BY cord_id, interval_index
            """)
            import_registry(db, okr_dir / registry[0])
        db.execute("DETACH DATABASE curation")
        if db.execute("PRAGMA integrity_check").fetchone() != ("ok",):
            raise ValueError("Large SQLite integrity validation failed")
        export_csv(db, CORD_QUERY, csv_dir / "cord.csv")
        export_csv(db, QUIPU_QUERY, csv_dir / "quipu.csv")
        tables.extend(("source_manifest", "source_record", "accepted_knot", "accepted_color", "okr_registry"))
        for table in tables:
            export_csv(db, f"SELECT * FROM {quote(table)} ORDER BY rowid", csv_dir / f"{table}.csv")
