-- Runs once, when the database volume is new. Passwords for this machine only: real ones come from a
-- secret store. The program's `init` gives these accounts their rights (database/roles.sql), and
-- leaves accounts that already exist as they are.
CREATE ROLE vehicle_server LOGIN PASSWORD 'local-server';
CREATE ROLE vehicle_worker LOGIN PASSWORD 'local-worker';
-- postgres-exporter: reads statistics, never vehicle data.
CREATE ROLE monitoring LOGIN PASSWORD 'local-monitoring' IN ROLE pg_monitor;
