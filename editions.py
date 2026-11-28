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
    inventory = medium.execute("SELECT quipu_id FROM quipu ORDER BY quipu_id")
    rows = medium.execute("""
        SELECT c.cord_id, c.quipu_id,
               json_extract(q.okr_ids, '$[' || (c.record_index - 1) || ']'),
               c.recorded_order, c.total_value, c.color_pattern,
               c.okr_group_id, c.group_spacing_cm
        FROM cord AS c JOIN quipu AS q USING (quipu_id)
        WHERE c.okr_level = 1
    """)
    with closing(sqlite3.connect(destination / "quipus.sqlite")) as db:
        db.execute("PRAGMA foreign_keys = ON")
        with db:
            db.execute("""
                CREATE TABLE quipu (
                    quipu_id TEXT NOT NULL PRIMARY KEY
                        CHECK (quipu_id GLOB 'QU[0-9][0-9][0-9][0-9]')
                ) WITHOUT ROWID
            """)
            db.executemany("INSERT INTO quipu VALUES (?)", inventory)
            db.execute("""
                CREATE TABLE cord (
                    cord_id TEXT NOT NULL PRIMARY KEY,
                    quipu_id TEXT NOT NULL REFERENCES quipu(quipu_id),
                    okr_id TEXT NOT NULL,
                    recorded_order INTEGER,
                    total_value INTEGER,
                    color_pattern TEXT,
                    okr_group_id INTEGER,
                    group_spacing_cm REAL
                )
            """)
            db.executemany("INSERT INTO cord VALUES (?, ?, ?, ?, ?, ?, ?, ?)", rows)
            db.execute("CREATE INDEX cord_by_quipu ON cord(quipu_id, okr_id, recorded_order, cord_id)")
        export_csv(db, QUIPU_QUERY, destination / "quipus.csv")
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
            target_name = quote(target)
            db.execute(f"CREATE TABLE {target_name} AS SELECT * FROM {source} ORDER BY rowid")
            source_count = db.execute(f"SELECT COUNT(*) FROM {source}").fetchone()[0]
            output_count = db.execute(f"SELECT COUNT(*) FROM {target_name}").fetchone()[0]
            if source_count != output_count:
                raise ValueError(f"Source row count mismatch for {target}")
            fields = {row[1].upper() for row in db.execute(f"PRAGMA table_info({target_name})")}
            if "KHIPU_ID" in fields:
                owner = "raw.KHIPU_ID"
            elif table in ("knot", "knot_cluster"):
                owner = "(SELECT c.KHIPU_ID FROM upstream.cord AS c WHERE c.CORD_ID = raw.CORD_ID)"
            else:
                output.append(target)
                continue
            db.execute(f"ALTER TABLE {target_name} ADD COLUMN quipu_id TEXT REFERENCES quipu(quipu_id)")
            db.execute(f"""
                UPDATE {target_name} AS raw SET quipu_id = (
                    SELECT r.quipu_id FROM source_record AS r
                    WHERE r.source = ? AND r.okr_quipu_id = {owner}
                )
            """, (namespace,))
            if table in ("khipu_main", "cord", "knot"):
                index = quote(f"{target}_by_quipu")
                db.execute(f"CREATE INDEX {index} ON {target_name}(quipu_id) WHERE quipu_id IS NOT NULL")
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
        db.execute("PRAGMA foreign_keys = ON")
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
                CREATE TABLE source_record (
                    source TEXT NOT NULL,
                    okr_quipu_id INTEGER NOT NULL,
                    quipu_id TEXT NOT NULL REFERENCES quipu(quipu_id),
                    record_index INTEGER NOT NULL CHECK (record_index > 0),
                    okr_id TEXT NOT NULL,
                    PRIMARY KEY (source, okr_quipu_id)
                )
            """)
            db.execute("""
                INSERT INTO source_record
                SELECT r.source, r.okr_quipu_id, r.quipu_id, r.record_index,
                       json_extract(q.okr_ids, '$[' || (r.record_index - 1) || ']') AS okr_id
                FROM curation.source_record AS r JOIN quipu AS q USING (quipu_id)
                ORDER BY r.source, r.okr_quipu_id
            """)
            db.execute("""
                CREATE TABLE accepted_knot (
                    cord_id TEXT NOT NULL REFERENCES cord(cord_id),
                    okr_knot_id INTEGER NOT NULL,
                    quipu_id TEXT NOT NULL REFERENCES quipu(quipu_id),
                    PRIMARY KEY (cord_id, okr_knot_id)
                )
            """)
            db.execute("""
                INSERT INTO accepted_knot
                SELECT k.cord_id, k.okr_knot_id, c.quipu_id
                FROM curation.accepted_knot AS k JOIN cord AS c USING (cord_id)
                ORDER BY k.cord_id, k.okr_knot_id
            """)
            db.execute("""
                CREATE TABLE accepted_color (
                    cord_id TEXT NOT NULL REFERENCES cord(cord_id),
                    interval_index INTEGER NOT NULL,
                    expression TEXT,
                    quipu_id TEXT NOT NULL REFERENCES quipu(quipu_id),
                    PRIMARY KEY (cord_id, interval_index)
                )
            """)
            db.execute("""
                INSERT INTO accepted_color
                SELECT a.cord_id, a.interval_index, a.expression, c.quipu_id
                FROM curation.accepted_color AS a JOIN cord AS c USING (cord_id)
                ORDER BY a.cord_id, a.interval_index
            """)
            import_registry(db, okr_dir / registry[0])
        db.execute("DETACH DATABASE curation")
        tables = []
        for namespace, (filename, _) in sources.items():
            tables.extend(copy_source_tables(db, okr_dir / filename, namespace))
        db.execute("VACUUM")
        if db.execute("PRAGMA foreign_key_check").fetchone() is not None:
            raise ValueError("Large SQLite foreign-key validation failed")
        if db.execute("PRAGMA integrity_check").fetchone() != ("ok",):
            raise ValueError("Large SQLite integrity validation failed")
        export_csv(db, CORD_QUERY, csv_dir / "cord.csv")
        export_csv(db, QUIPU_QUERY, csv_dir / "quipu.csv")
        tables.extend(("source_manifest", "source_record", "accepted_knot", "accepted_color", "okr_registry"))
        for table in tables:
            export_csv(db, f"SELECT * FROM {quote(table)} ORDER BY rowid", csv_dir / f"{table}.csv")
