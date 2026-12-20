from graph.normalize import normalize


def store_graph(conn, entities, relations, source_url, doc_id):
    with conn.transaction():
        with conn.cursor() as cur:
            ids = {}
            for entity in entities:
                node = normalize(entity)
                cur.execute("INSERT INTO graph_nodes (name, type) VALUES (%s, %s) ON CONFLICT (name, type) DO UPDATE SET name = EXCLUDED.name RETURNING id", (node.name, node.type))
                ids[entity] = cur.fetchone()[0]
            for edge in relations:
                cur.execute("INSERT INTO graph_edges (src, dst, relation, evidence_text, source_url, doc_id) VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT (src, dst, relation, source_url) DO UPDATE SET evidence_text = EXCLUDED.evidence_text, doc_id = EXCLUDED.doc_id", (ids[edge.src], ids[edge.dst], edge.relation, edge.evidence_text, source_url, doc_id))
