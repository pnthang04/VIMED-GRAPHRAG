import argparse
import json
import os

from graph.extract import OpenAICompatible, extract
from graph.store import store_graph


def main(argv=None, llm=None, conn=None):
    parser = argparse.ArgumentParser(description="Extract a knowledge graph from JSONL")
    parser.add_argument("data")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--model", default=os.environ.get("GRAPH_LLM_MODEL") or os.environ.get("OPENROUTER_MODEL"))
    args = parser.parse_args(argv)
    if args.limit is not None and args.limit < 0:
        parser.error("--limit must be nonnegative")
    if llm is None:
        if not args.model:
            parser.error("--model or GRAPH_LLM_MODEL is required")
        llm = OpenAICompatible(args.model)
    owned = None
    if not args.dry_run and conn is None:
        import psycopg

        owned = psycopg.connect(os.environ["DATABASE_URL"])
        conn = owned
    try:
        with open(args.data, encoding="utf-8") as stream:
            for index, line in enumerate(stream):
                if args.limit is not None and index >= args.limit:
                    break
                doc = json.loads(line)
                entities, relations = extract(llm, doc["title"], doc["summary"])
                if args.dry_run:
                    print(json.dumps({"id": doc["id"], "entities": len(entities), "relations": len(relations)}))
                else:
                    store_graph(conn, entities, relations, doc["source_url"], str(doc["id"]))
    finally:
        if owned is not None:
            owned.close()


if __name__ == "__main__":
    main()
