-- One account may run several phones at once, so an owner can have more than one active session.
DROP INDEX IF EXISTS idx_live_owner_active;
CREATE INDEX idx_live_active ON live_sessions(owner_id) WHERE status='active';
