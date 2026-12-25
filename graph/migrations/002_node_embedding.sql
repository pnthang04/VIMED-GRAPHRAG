-- Used by the backend to find the entities nearest to a question. Nodes without an embedding are ignored.
CREATE EXTENSION IF NOT EXISTS vector;
ALTER TABLE graph_nodes ADD COLUMN IF NOT EXISTS embedding vector(1536);
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_attribute WHERE attrelid = 'graph_nodes'::regclass AND attname = 'embedding' AND atttypid = 'vector'::regtype AND NOT attisdropped) THEN
        CREATE INDEX IF NOT EXISTS idx_graph_nodes_embedding ON graph_nodes USING hnsw (embedding vector_cosine_ops);
    END IF;
END $$;
