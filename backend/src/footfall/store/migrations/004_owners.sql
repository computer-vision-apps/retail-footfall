-- Schema version 4. Every upload belongs to one visitor, like sources already do (and sessions through their source).
-- Rows written before this version belong to the single local operator ('local'); in a public demo they expire
-- with everything else and no visitor can reach them.
ALTER TABLE uploads ADD COLUMN owner_id TEXT NOT NULL DEFAULT 'local';
CREATE INDEX ix_uploads_owner ON uploads (owner_id);
CREATE INDEX ix_sources_owner ON sources (owner_id);
