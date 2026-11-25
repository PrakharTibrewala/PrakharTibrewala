ALTER TABLE portfolio_snapshot ADD COLUMN IF NOT EXISTS title_candidates TEXT[];
ALTER TABLE portfolio_snapshot ADD COLUMN IF NOT EXISTS match_method TEXT;
ALTER TABLE portfolio_snapshot ADD COLUMN IF NOT EXISTS match_score NUMERIC;
