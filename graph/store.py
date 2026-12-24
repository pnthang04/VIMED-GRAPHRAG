from graph.normalize import normalize


def store_graph(conn, entities, relations, source_url, doc_id):
    """Add the entities and relations of one article.

    A node that already exists is left alone: it keeps its embedding and adds nothing to the vector index.
    Rows are sent together because one round trip per row is slow against a remote database.
    """
    nodes = {entity: normalize(entity) for entity in entities}
    names, types = [node.name for node in nodes.values()], [node.type for node in nodes.values()]
    with conn.transaction():
        with conn.cursor() as cur:
            cur.execute("INSERT INTO graph_nodes (name, type) SELECT * FROM unnest(%s::text[], %s::text[]) ON CONFLICT DO NOTHING", (names, types))
            cur.execute("SELECT name, type, id FROM graph_nodes WHERE (name, type) IN (SELECT * FROM unnest(%s::text[], %s::text[]))", (names, types))
            found = {(name, kind): node_id for name, kind, node_id in cur.fetchall()}
            ids = {entity: found[node.name, node.type] for entity, node in nodes.items()}
            cur.executemany("INSERT INTO graph_edges (src, dst, relation, evidence_text, source_url, doc_id) VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT (src, dst, relation, source_url) DO UPDATE SET evidence_text = EXCLUDED.evidence_text, doc_id = EXCLUDED.doc_id",
                            [(ids[edge.src], ids[edge.dst], edge.relation, edge.evidence_text, source_url, doc_id) for edge in relations])
