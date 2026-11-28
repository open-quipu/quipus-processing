# Open Quipu Research Database · Build

Builds the Small, Medium, and Large editions of the [Open Quipu Research Database](https://github.com/open-quipu/quipus). The [SQL schema](./schema.sql) defines the two canonical research tables, `quipu` and `cord`.

## Reproduce the published edition

Requires Python 3.9 or later with a SQLite build that supports JSON functions. No external Python packages are needed.

1. Download and extract [Open Khipu Repository 2.1.0](https://doi.org/10.5281/zenodo.18025748). Its `data/` directory must contain `khipu.db`, `KH0002_0010/AS1-AS9.db`, and `okr-kh-numbers.csv`.
2. From this repository, run:

   ```sh
   python3 build.py --okr-dir /path/to/open-khipu-repository-2.1.0/data
   ```

The build verifies the upstream files' SHA-256 checksums and writes:

| Directory | Files |
| --- | --- |
| `dist/small/` | `quipus.sqlite`, `quipus.csv`, and `cords.csv`: a one-column QU inventory and level-one cords with order, value, color, group ID, and recorded group spacing. |
| `dist/medium/` | `quipus.sqlite`, `quipus.csv`, and `cords.csv`: the complete curated research tables. |
| `dist/large/` | `quipus.sqlite` and `csv/`: Medium, the original source tables, the KH registry, and curation cross-references. |

Use `--output` to select a different directory. The build writes a `SHA256SUMS` file for all exports. CSVs should match the published exports byte for byte. For SQLite, compare the schema and rows: the binary layout can vary by SQLite version.

## Inputs and processing rules

- **OKR SQLite files:** supply source ordinals, cord levels, classifications, group IDs, spacing, and numerical knot contributions. `SPACING` is joined by `CLUSTER_ID` within each source file; no new distance is calculated.
- **OKR KH registry:** the published CSV is imported into Large alongside the two source databases. Source tables are copied under separate namespaces, retaining their original columns and values. For source rows with a quipu association, a `quipu_id` foreign key is added where the curated cross-reference resolves the record. Unassigned source rows are retained with a `NULL` key.
- **[`inputs/curation.sqlite`](./inputs/curation.sqlite):** pins the Ecosistema del Quipu inventory, unambiguous KH mappings, accepted parent relationships, accepted knot IDs, accepted color expressions in interval order, and Khipu Field Guide image links. Shared records are not assigned to individual segments without a documented mapping.
- **Derived value and color:** a complete total is produced only when all source knots are accepted and their contributions are positive integers. Color expressions preserve their recorded order, with incomplete records marked as partial. Missing values remain `NULL`.

The snapshot uses the Ecosistema del Quipu inventory and record mappings, the curated `research_cord`, `research_cord_parent`, `research_knot`, and `research_color` tables, and the image links fixed for this edition. It does not contain a copy of the published database.

Licensed under [MIT](./LICENSE). The [original OKR license notice](./LICENSE-OKR.txt) is retained.
