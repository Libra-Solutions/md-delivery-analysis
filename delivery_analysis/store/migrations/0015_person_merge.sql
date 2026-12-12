-- One row per person merged into another from the Teams page, with what the merge moved, so it can be undone.
-- `detail` is JSON: the merged person's identities, team and comparison-group rows and cohort entry, which of
-- those the kept person gained, and the kept person's flags before the merge.
CREATE TABLE person_merge (
    merge_id TEXT PRIMARY KEY,
    kept_id TEXT NOT NULL,
    merged_id TEXT NOT NULL,
    merged_name TEXT,
    detail TEXT NOT NULL,
    merged_at TEXT NOT NULL,
    undone_at TEXT
);
CREATE INDEX person_merge_open ON person_merge (undone_at, merged_at);
