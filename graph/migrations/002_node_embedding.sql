-- Used by the backend to find the entities nearest to a question. Nodes without an embedding are ignored.
CREATE EXTENSION IF NOT EXISTS vector;
ALTER TABLE graph_nodes ADD COLUMN IF NOT EXISTS embedding vector(1536);
CREATE INDEX IF NOT EXISTS idx_graph_nodes_embedding ON graph_nodes USING hnsw (embedding vector_cosine_ops);
