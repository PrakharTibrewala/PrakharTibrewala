-- One canonical snapshot per scheme-month (latest passing load wins; failing ones stay visible via QA).
CREATE OR REPLACE VIEW v_portfolio AS
SELECT DISTINCT ON (ps.scheme_id, ps.as_of_date) ps.*
FROM portfolio_snapshot ps
WHERE ps.scheme_id IS NOT NULL AND ps.recon_status = 'pass'
ORDER BY ps.scheme_id, ps.as_of_date, ps.raw_file_id DESC, ps.snapshot_id DESC;

-- Acceptance view: every in-scope live scheme x month is either loaded-and-passing or has an open QA reason.
CREATE OR REPLACE VIEW v_coverage AS
SELECT s.scheme_id, s.scheme_name, a.short_code AS amc, s.scope_tier, s.category_canonical, ps.as_of_date,
       ps.recon_status, ps.snapshot_id
FROM scheme s JOIN amc a USING (amc_id)
LEFT JOIN portfolio_snapshot ps ON ps.scheme_id = s.scheme_id;
