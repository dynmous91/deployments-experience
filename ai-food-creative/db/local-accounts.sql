-- Runs once, when the database is new. The pipeline's "init" gives these accounts their rights and keeps
-- the passwords. These passwords only open the local container; real ones belong in a secret store.
CREATE ROLE mealplan_service LOGIN PASSWORD 'local-service';
CREATE ROLE mealplan_pipeline LOGIN PASSWORD 'local-pipeline';
