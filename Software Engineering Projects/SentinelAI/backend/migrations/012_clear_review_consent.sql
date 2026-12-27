ALTER TABLE cases ADD COLUMN clear_review_consent INTEGER NOT NULL DEFAULT 0 CHECK(clear_review_consent IN (0,1));
ALTER TABLE live_sessions ADD COLUMN clear_review_consent INTEGER NOT NULL DEFAULT 0 CHECK(clear_review_consent IN (0,1));
