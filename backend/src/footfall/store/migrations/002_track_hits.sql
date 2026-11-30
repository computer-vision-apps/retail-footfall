-- Schema version 2. How many frames the track had been seen when it was counted: an honest stand-in for track
-- quality. Rows written before this version have no value (NULL).
ALTER TABLE crossing_events ADD COLUMN track_hits INTEGER CHECK (track_hits IS NULL OR track_hits >= 0);
