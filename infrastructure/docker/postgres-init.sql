-- Runs once on first start of an empty postgres data volume (pgvector/pgvector image).
CREATE EXTENSION IF NOT EXISTS vector;
