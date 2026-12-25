DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_attribute WHERE attrelid = 'graph_nodes'::regclass AND attname = 'embedding' AND atttypid = 'vector'::regtype AND NOT attisdropped) THEN
        DROP INDEX IF EXISTS idx_graph_nodes_embedding;
        ALTER TABLE graph_nodes ALTER COLUMN embedding TYPE halfvec(1536) USING embedding::halfvec(1536);
    END IF;
END $$;
CREATE INDEX IF NOT EXISTS idx_graph_nodes_embedding ON graph_nodes USING hnsw (embedding halfvec_cosine_ops);
