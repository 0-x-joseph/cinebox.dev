            CREATE EXTENSION IF NOT EXISTS vector;

            CREATE TABLE IF NOT EXISTS catalog_items (
                tmdb_id BIGINT NOT NULL,
                content_type VARCHAR(10) NOT NULL,
                title TEXT NOT NULL,
                original_title TEXT NOT NULL,
                overview TEXT NOT NULL,
                original_language VARCHAR(10),
                release_date TEXT,
                vote_average DOUBLE PRECISION,
                vote_count INTEGER,
                popularity DOUBLE PRECISION,
                adult INTEGER NOT NULL,
                poster_path TEXT,
                backdrop_path TEXT,
                text_document TEXT,
                text_embedding vector(384),
                poster_embedding vector(512),
                embedding_version INTEGER,
                poster_embedding_version INTEGER,
                poster_embedding_error TEXT,
                poster_embedding_attempted_at TIMESTAMP,
                PRIMARY KEY (tmdb_id, content_type)
            );

            CREATE TABLE IF NOT EXISTS catalog_item_genres (
                catalog_tmdb_id BIGINT NOT NULL,
                content_type VARCHAR(10) NOT NULL,
                genre_id INTEGER NOT NULL,
                PRIMARY KEY (catalog_tmdb_id, content_type, genre_id),
                FOREIGN KEY (catalog_tmdb_id, content_type)
                    REFERENCES catalog_items (tmdb_id, content_type)
                    ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS catalog_item_people (
                catalog_tmdb_id BIGINT NOT NULL,
                content_type VARCHAR(10) NOT NULL,
                person_tmdb_id BIGINT NOT NULL,
                person_name TEXT NOT NULL,
                role_type VARCHAR(50) NOT NULL,
                character_name TEXT NOT NULL DEFAULT '',
                credit_order INTEGER,
                PRIMARY KEY (catalog_tmdb_id, content_type, person_tmdb_id, role_type, character_name),
                FOREIGN KEY (catalog_tmdb_id, content_type)
                    REFERENCES catalog_items (tmdb_id, content_type)
                    ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS catalog_item_keywords (
                catalog_tmdb_id BIGINT NOT NULL,
                content_type VARCHAR(10) NOT NULL,
                keyword_tmdb_id BIGINT NOT NULL,
                keyword_name TEXT NOT NULL,
                PRIMARY KEY (catalog_tmdb_id, content_type, keyword_tmdb_id),
                FOREIGN KEY (catalog_tmdb_id, content_type)
                    REFERENCES catalog_items (tmdb_id, content_type)
                    ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS interactions (
                id SERIAL PRIMARY KEY,
                user_id TEXT NOT NULL,
                tmdb_id BIGINT NOT NULL,
                content_type VARCHAR(10) NOT NULL DEFAULT 'movie',
                action VARCHAR(50) NOT NULL,
                rating_value DOUBLE PRECISION,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            ALTER TABLE interactions DROP COLUMN IF EXISTS media_type;
            ALTER TABLE interactions ADD COLUMN IF NOT EXISTS content_type VARCHAR(10) NOT NULL DEFAULT 'movie';
            ALTER TABLE interactions ADD COLUMN IF NOT EXISTS rating_value DOUBLE PRECISION;
            CREATE INDEX IF NOT EXISTS idx_interactions_user ON interactions(user_id);
            CREATE INDEX IF NOT EXISTS idx_interactions_item ON interactions(tmdb_id, content_type);

            CREATE TABLE IF NOT EXISTS conversations (
                id SERIAL PRIMARY KEY,
                conversation_id TEXT NOT NULL,
                user_id TEXT NOT NULL,
                role VARCHAR(20) NOT NULL,
                content TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            CREATE INDEX IF NOT EXISTS idx_conversations_conversation_id ON conversations(conversation_id);
            CREATE INDEX IF NOT EXISTS idx_conversations_owner
                ON conversations(conversation_id, user_id);

            ALTER TABLE catalog_items ADD COLUMN IF NOT EXISTS poster_embedding_version INTEGER;
            ALTER TABLE catalog_items ADD COLUMN IF NOT EXISTS poster_embedding_error TEXT;
            ALTER TABLE catalog_items ADD COLUMN IF NOT EXISTS poster_embedding_attempted_at TIMESTAMP;

            UPDATE catalog_items
            SET poster_embedding = NULL,
                poster_embedding_version = NULL
            WHERE poster_embedding IS NOT NULL
              AND poster_embedding_version IS NULL
              AND tmdb_id IN (
                  SELECT tmdb_id
                  FROM catalog_items
                  GROUP BY tmdb_id
                  HAVING COUNT(DISTINCT content_type) > 1
              );

            UPDATE catalog_items
            SET poster_embedding_version = 1
            WHERE poster_embedding IS NOT NULL
              AND poster_embedding_version IS NULL;
