"""Load an extracted graph file into PostgreSQL.

DATABASE_URL=... python -m graph.load graph.jsonl

Each line has id, source_url, status, entities [{name, type}] and relations
[{src, relation, dst, evidence_text}]. Loading an article again replaces its edges.
"""
import argparse
import json
import os
from pathlib import Path

from graph.schema import Entity, Relation
from graph.store import store_graph

MIGRATIONS = sorted((Path(__file__).parent / "migrations").glob("*.sql"))


def migrate(conn):
    """Create or update the graph tables.

    ALTER TABLE locks out readers until its transaction ends, even when there is nothing to change,
    so this must not share a transaction with the slow load.
    """
    with conn.transaction():
        for migration in MIGRATIONS:
            conn.execute(migration.read_text(encoding="utf-8"))


def load_graph(conn, lines):
    """Store every usable record in one transaction; return counts. The tables must exist (see migrate)."""
    counts = {"articles": 0, "relations": 0, "skipped": 0}
    with conn.transaction():
        for line in lines:
            if not line.strip():
                continue
            record = json.loads(line)
            if record.get("status", "ok") != "ok":
                counts["skipped"] += 1
                continue
            entities = {e["name"]: Entity(e["name"], e["type"]) for e in record["entities"]}
            relations = [Relation(entities[r["src"]], entities[r["dst"]], r["relation"], r["evidence_text"])
                         for r in record["relations"]]
            conn.execute("DELETE FROM graph_edges WHERE doc_id = %s", (str(record["id"]),))
            store_graph(conn, list(entities.values()), relations, record["source_url"], str(record["id"]))
            counts["articles"] += 1
            counts["relations"] += len(relations)
    return counts


def main(argv=None):
    parser = argparse.ArgumentParser(description="Load an extracted graph file into PostgreSQL")
    parser.add_argument("data")
    args = parser.parse_args(argv)
    import psycopg

    # prepare_threshold: Neon's pooled address does not keep prepared statements
    with psycopg.connect(os.environ["DATABASE_URL"], prepare_threshold=None) as conn, open(args.data, encoding="utf-8") as lines:
        migrate(conn)
        print(json.dumps(load_graph(conn, lines)))


if __name__ == "__main__":
    main()
