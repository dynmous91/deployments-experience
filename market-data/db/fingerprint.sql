-- What a restored copy must match: the rows of every table, and every daily closing price (AC-16).
SET TIME ZONE 'UTC';
SELECT 'quotation', count(*) FROM quotation;
SELECT 'price_1s', count(*) FROM price_1s;
SELECT 'price_1m', count(*) FROM price_1m;
SELECT 'price_1h', count(*) FROM price_1h;
SELECT 'price_1d', count(*) FROM price_1d;
SELECT 'recording_gap', count(*) FROM recording_gap;
SELECT 'status_period', count(*) FROM status_period;
SELECT 'daily_check', count(*) FROM daily_check;
SELECT 'daily closes', md5(coalesce(string_agg(concat_ws(' ', quotation_id, bucket, close), ',' ORDER BY quotation_id, bucket), '')) FROM price_1d;
