-- as_of_date is the PERIOD key (calendar month-end of the month the portfolio covers);
-- the date printed in the file (often the last business day) is kept verbatim in printed_as_of.
ALTER TABLE portfolio_snapshot ADD COLUMN IF NOT EXISTS printed_as_of DATE;
UPDATE portfolio_snapshot SET printed_as_of = as_of_date WHERE printed_as_of IS NULL;
UPDATE portfolio_snapshot
   SET as_of_date = (date_trunc('month', as_of_date) + interval '1 month - 1 day')::date
 WHERE as_of_date <> (date_trunc('month', as_of_date) + interval '1 month - 1 day')::date;
