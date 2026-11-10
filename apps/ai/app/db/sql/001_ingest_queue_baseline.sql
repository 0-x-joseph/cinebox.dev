            CREATE TABLE IF NOT EXISTS {table} (
                tmdb_id BIGINT NOT NULL,
                content_type VARCHAR(10) NOT NULL CHECK (content_type IN ('movie', 'tv')),
                popularity REAL NOT NULL DEFAULT 0.0,
                status VARCHAR(20) NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'in_progress', 'done', 'skipped', 'failed')),
                attempts INTEGER NOT NULL DEFAULT 0,
                last_error TEXT,
                skip_reason TEXT,
                enqueued_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
                claimed_at TIMESTAMP WITH TIME ZONE,
                processed_at TIMESTAMP WITH TIME ZONE,
                PRIMARY KEY (tmdb_id, content_type)
            );

            CREATE INDEX IF NOT EXISTS {index}
                ON {table} (status, popularity DESC);
