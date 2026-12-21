-- What a restored copy must match: the rows of every table that holds results or decisions, and
-- every trip's identity and distance (the design's "Correct trips").
SET TIME ZONE 'UTC';
SET search_path = vehicle_analytics;
SELECT 'vehicle', count(*) FROM vehicle;
SELECT 'ownership', count(*) FROM ownership;
SELECT 'vehicle_status', count(*) FROM vehicle_status;
SELECT 'health_condition', count(*) FROM health_condition;
SELECT 'reading', count(*) FROM reading;
SELECT 'trip', count(*) FROM trip;
SELECT 'daily_total', count(*) FROM daily_total;
SELECT 'last_service', count(*) FROM last_service;
SELECT 'erasure', count(*) FROM erasure;
SELECT 'day_file', count(*) FROM day_file;
SELECT 'result_file', count(*) FROM result_file;
SELECT 'trips', md5(coalesce(string_agg(concat_ws(' ', vehicle_id, started_at, ended_at, distance_m), ',' ORDER BY vehicle_id, started_at), '')) FROM trip;
