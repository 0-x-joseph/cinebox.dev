-- Create dedicated test database if it does not already exist
SELECT 'CREATE DATABASE cinebox_ai_test'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'cinebox_ai_test')\gexec

-- Enable vector extension on the test database
\connect cinebox_ai_test
CREATE EXTENSION IF NOT EXISTS vector;
