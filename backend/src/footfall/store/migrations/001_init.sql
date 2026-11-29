-- Schema version 1. Timestamps are UTC ISO-8601 strings ending in Z. Counts are derived from crossing_events.

CREATE TABLE sources (
  source_id      TEXT PRIMARY KEY,
  name           TEXT NOT NULL CHECK (length(name) BETWEEN 1 AND 80),
  kind           TEXT NOT NULL CHECK (kind IN ('sample')),
  sample_id      TEXT NOT NULL,
  owner_id       TEXT NOT NULL,
  config_version INTEGER NOT NULL CHECK (config_version >= 1),
  config_json    TEXT NOT NULL,
  timezone       TEXT NOT NULL,
  retention_days INTEGER NOT NULL CHECK (retention_days BETWEEN 1 AND 3650),
  created_at_utc TEXT NOT NULL
);

CREATE TABLE count_sessions (
  session_id         TEXT PRIMARY KEY,
  source_id          TEXT NOT NULL REFERENCES sources (source_id) ON DELETE CASCADE,
  started_at_utc     TEXT NOT NULL,
  ended_at_utc       TEXT,
  model_version      TEXT NOT NULL,
  line_config_json   TEXT NOT NULL,
  config_version     INTEGER NOT NULL,
  initial_occupancy  INTEGER NOT NULL,
  status             TEXT NOT NULL CHECK (status IN ('QUEUED', 'RUNNING', 'STOPPED', 'COMPLETED', 'FAILED', 'INTERRUPTED')),
  last_frame         INTEGER NOT NULL DEFAULT 0,
  frames_total       INTEGER,
  fps                REAL,
  speed              REAL NOT NULL DEFAULT 0,
  error_code         TEXT,
  stats_json         TEXT
);
CREATE INDEX ix_sessions_source ON count_sessions (source_id);

CREATE TABLE crossing_events (
  event_id           TEXT PRIMARY KEY,
  session_id         TEXT NOT NULL REFERENCES count_sessions (session_id) ON DELETE CASCADE,
  source_id          TEXT NOT NULL,
  track_ephemeral_id INTEGER,
  direction          TEXT NOT NULL CHECK (direction IN ('IN', 'OUT')),
  occurred_at_utc    TEXT NOT NULL,
  frame_index        INTEGER NOT NULL CHECK (frame_index >= 0),
  confidence         REAL NOT NULL CHECK (confidence BETWEEN 0 AND 1),
  algorithm_version  TEXT NOT NULL,
  UNIQUE (session_id, frame_index, track_ephemeral_id, direction)
);
CREATE INDEX ix_events_session_frame ON crossing_events (session_id, frame_index, event_id);

CREATE TABLE occupancy_adjustments (
  adjustment_id TEXT PRIMARY KEY,
  session_id    TEXT NOT NULL REFERENCES count_sessions (session_id) ON DELETE CASCADE,
  amount        INTEGER NOT NULL CHECK (amount != 0 AND amount BETWEEN -1000 AND 1000),
  reason        TEXT NOT NULL CHECK (length(reason) BETWEEN 1 AND 200),
  actor         TEXT NOT NULL,
  at_utc        TEXT NOT NULL
);

CREATE TABLE processing_health (
  source_id         TEXT PRIMARY KEY REFERENCES sources (source_id) ON DELETE CASCADE,
  last_frame_at_utc TEXT,
  last_error_code   TEXT,
  status            TEXT NOT NULL,
  updated_at_utc    TEXT NOT NULL
);

CREATE TABLE audit_log (
  audit_id INTEGER PRIMARY KEY AUTOINCREMENT,
  at_utc   TEXT NOT NULL,
  actor    TEXT NOT NULL,
  action   TEXT NOT NULL,
  resource TEXT NOT NULL,
  detail   TEXT NOT NULL
);
