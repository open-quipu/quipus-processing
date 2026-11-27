# Open Quipu Research Database · Build

Builds `quipus.sqlite` and `cords.csv` for the [Open Quipu Research Database](https://github.com/open-quipu/quipus). The [SQL schema](./schema.sql) defines the two research tables, `quipu` and `cord`.

## Reproduce the published edition

Requires Python 3.9 or later with a SQLite build that supports JSON functions. No external Python packages are needed.

1. Download and extract [Open Khipu Repository 2.1.0](https://doi.org/10.5281/zenodo.18025748). Its `data/` directory must contain `khipu.db` and `KH0002_0010/AS1-AS9.db`.
2. From this repository, run:

   ```sh
   python3 build.py --okr-dir /path/to/open-khipu-repository-2.1.0/data
   ```

The build verifies the two upstream SHA-256 checksums and writes `dist/quipus.sqlite` and `dist/cords.csv`. Use `--output` to select a different directory. This edition contains 600 inventory entries and 52,706 cords. The CSV should match the published export byte for byte. For SQLite, compare the schema and rows: the binary layout can vary by SQLite version.

## Inputs and processing rules

- **OKR SQLite files:** supply source ordinals, cord levels, classifications, group IDs, spacing, and numerical knot contributions. `SPACING` is joined by `CLUSTER_ID` within each source file; no new distance is calculated.
- **[`inputs/curation.sqlite`](./inputs/curation.sqlite):** pins the Ecosistema del Quipu inventory, unambiguous KH mappings, accepted parent relationships, accepted knot IDs, accepted color expressions in interval order, and Khipu Field Guide image links. Shared records are not assigned to individual segments without a documented mapping.
- **Derived value and color:** a complete total is produced only when all source knots are accepted and their contributions are positive integers. Color expressions preserve their recorded order, with incomplete records marked as partial. Missing values remain `NULL`.

The snapshot uses the Ecosistema del Quipu inventory and record mappings, the curated `research_cord`, `research_cord_parent`, `research_knot`, and `research_color` tables, and the image links fixed for this edition. It does not contain a copy of the published database.

Licensed under [MIT](./LICENSE). The [original OKR license notice](./LICENSE-OKR.txt) is retained.
