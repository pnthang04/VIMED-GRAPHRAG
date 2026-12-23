CREATE TABLE IF NOT EXISTS graph_nodes (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name TEXT NOT NULL,
    type TEXT NOT NULL CHECK (type IN ('disease', 'symptom', 'risk_factor', 'test', 'drug_class', 'treatment', 'complication', 'body_part', 'other')),
    UNIQUE (name, type)
);
CREATE TABLE IF NOT EXISTS graph_edges (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    src BIGINT NOT NULL REFERENCES graph_nodes(id),
    dst BIGINT NOT NULL REFERENCES graph_nodes(id),
    relation TEXT NOT NULL,
    evidence_text TEXT NOT NULL,
    source_url TEXT NOT NULL,
    doc_id TEXT NOT NULL,
    UNIQUE (src, dst, relation, source_url)
);
