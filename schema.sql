CREATE TABLE quipu (
    quipu_id TEXT NOT NULL PRIMARY KEY
        CHECK (quipu_id GLOB 'QU[0-9][0-9][0-9][0-9]'),
    alias TEXT,
    museum TEXT,
    provenance TEXT,
    okr_ids TEXT NOT NULL DEFAULT '[]'
        CHECK (json_valid(okr_ids) AND json_type(okr_ids) = 'array'),
    image_url TEXT
) WITHOUT ROWID;

CREATE TABLE cord (
    cord_id TEXT NOT NULL PRIMARY KEY,
    quipu_id TEXT NOT NULL REFERENCES quipu(quipu_id),
    record_index INTEGER NOT NULL CHECK (record_index > 0),
    recorded_order INTEGER,
    total_value INTEGER,
    color_pattern TEXT,
    value_status TEXT NOT NULL CHECK (
        value_status IN ('available', 'no_knots', 'omitted_knots', 'invalid_contribution')
    ),
    color_status TEXT NOT NULL CHECK (color_status IN ('complete', 'partial', 'absent')),
    okr_level INTEGER NOT NULL CHECK (okr_level <> 0),
    parent_cord_id TEXT REFERENCES cord(cord_id) DEFERRABLE INITIALLY DEFERRED,
    okr_classification TEXT,
    okr_group_id INTEGER,
    group_spacing_cm REAL
);

CREATE INDEX cord_by_parent ON cord(parent_cord_id, recorded_order, cord_id)
    WHERE parent_cord_id IS NOT NULL;
CREATE INDEX cord_by_record ON cord(quipu_id, record_index, okr_level, recorded_order, cord_id);
