-- Role per person: admin, viewer_all or viewer_qa. is_admin stays and always equals (role = 'admin').
ALTER TABLE app_user ADD COLUMN role TEXT NOT NULL DEFAULT 'viewer_all'
    CHECK (role IN ('admin', 'viewer_all', 'viewer_qa'));
UPDATE app_user SET role = 'admin' WHERE is_admin = 1;

-- Some databases reached version 16 without 0015's person_merge table (0016 was renumbered from 0015 during a
-- merge), so create it here when it is missing. The DDL is copied exactly from 0015_person_merge.sql.
CREATE TABLE IF NOT EXISTS person_merge (
    merge_id TEXT PRIMARY KEY,
    kept_id TEXT NOT NULL,
    merged_id TEXT NOT NULL,
    merged_name TEXT,
    detail TEXT NOT NULL,
    merged_at TEXT NOT NULL,
    undone_at TEXT
);
CREATE INDEX IF NOT EXISTS person_merge_open ON person_merge (undone_at, merged_at);
