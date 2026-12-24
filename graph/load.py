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

MIGRATION = Path(__file__).parent / "migrations" / "001_graph.sql"


def load_graph(conn, lines):
    """Store every usable record in one transaction; return counts."""
    counts = {"articles": 0, "relations": 0, "skipped": 0}
    with conn.transaction():
        conn.execute(MIGRATION.read_text(encoding="utf-8"))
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

    with psycopg.connect(os.environ["DATABASE_URL"]) as conn, open(args.data, encoding="utf-8") as lines:
        print(json.dumps(load_graph(conn, lines)))


if __name__ == "__main__":
    main()
