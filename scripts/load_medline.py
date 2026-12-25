"""Fill the app database with the MedlinePlus articles and their extracted graph.

python scripts/load_medline.py --articles articles.jsonl --graph graph.jsonl [--dry-run]

Needs DATABASE_URL and OPENROUTER_API_KEY, from the environment or the repo's .env file.
Safe to run again: unchanged articles are skipped and an interrupted run resumes.
The graph file may cover only some of the articles.
Stored vectors do not record their model, so changing EMBEDDING_MODEL_NAME needs an empty database.
"""
import argparse
import ast
import json
import logging
import os
import sys
import time
import traceback
from pathlib import Path

import psycopg
import requests
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from graph.load import load_graph, migrate  # noqa: E402
from graph.normalize import normalize  # noqa: E402
from graph.schema import Entity  # noqa: E402

SCHEMA = ROOT / "backend/app/database/schema.sql"
PROMPT_SOURCE = ROOT / "backend/app/services/workspace_service.py"
WORKSPACE = "default"
EMBEDDING_MODEL = "qwen/qwen3-embedding-8b"
DIMENSIONS = 1536
TEXTS_PER_REQUEST = 64
GRAPH_ARTICLES_PER_COMMIT = 20
LINKED_NODES = "(SELECT src FROM graph_edges UNION SELECT dst FROM graph_edges)"


class LoadError(Exception):
    """An error whose message is safe to print."""


def setting(name, default=""):
    value = (os.environ.get(name) or dotenv_values(ROOT / ".env").get(name) or default).strip()
    if not value:
        raise LoadError(f"{name} is not set")
    return value


def read_jsonl(path):
    with open(path, encoding="utf-8") as lines:
        return [json.loads(line) for line in lines if line.strip()]


def system_prompt():
    """The backend's default prompt, read from its source: importing it needs packages this machine lacks."""
    for node in ast.parse(PROMPT_SOURCE.read_text(encoding="utf-8")).body:
        if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "DEFAULT_SYSTEM_PROMPT":
            return ast.literal_eval(node.value)
    raise LoadError(f"DEFAULT_SYSTEM_PROMPT not found in {PROMPT_SOURCE.name}")


def chunk_text(text, size=1200, overlap=150):
    """Split at spaces. Gives the same chunks as the backend's splitter for text on one line, as all articles are."""
    chunks, current, length = [], [], 0
    for index, word in enumerate(text.split()):
        piece = " " + word if index else word
        if current and length + len(piece) > size:
            chunks.append("".join(current).strip())
            while length > overlap or (length and length + len(piece) > size):
                length -= len(current.pop(0))
        current.append(piece)
        length += len(piece)
    return chunks + ["".join(current).strip()] if current else chunks


def article_chunks(article):
    return article["chunks"] if "chunks" in article else chunk_text(article["summary"])


def changed_articles(articles, stored):
    """Articles that differ from stored: {id: (title, content, source_url, embedded chunks)}."""
    return [a for a in articles
            if stored.get(a["id"]) != (a["title"], a["summary"], a["source_url"], article_chunks(a))]


def edges(record):
    """What graph.load stores for one record: {(source, relation, target): evidence}."""
    nodes = {e["name"]: normalize(Entity(e["name"], e["type"])) for e in record["entities"]}
    return {(nodes[r["src"]], r["relation"], nodes[r["dst"]]): r["evidence_text"] for r in record["relations"]}


def changed_records(records, stored):
    """Usable graph records that differ from stored: {article id: edges}."""
    return [r for r in records if r.get("status", "ok") == "ok" and stored.get(str(r["id"]), {}) != edges(r)]


def in_batches(articles):
    batch, texts = [], 0
    for article in articles:
        batch.append(article)
        texts += len(article_chunks(article))
        if texts >= TEXTS_PER_REQUEST:
            yield batch
            batch, texts = [], 0
    if batch:
        yield batch


def embed_texts(texts, key, base_url, model):
    """The backend's document embedding request, returned as pgvector literals."""
    for wait in (2, 5, 15, None):
        response = requests.post(
            f"{base_url.rstrip('/')}/embeddings",
            headers={"Authorization": f"Bearer {key}"},
            json={"model": model, "input": texts, "input_type": "search_document",
                  "dimensions": DIMENSIONS, "encoding_format": "float"},
            timeout=120,
        )
        if wait is None or not (response.status_code == 429 or response.status_code >= 500):
            break
        time.sleep(wait)
    if response.status_code == 401:
        raise LoadError("OpenRouter rejected the API key (401)")
    if response.status_code == 402:
        raise LoadError("the OpenRouter account has no credit left (402)")
    if response.status_code != 200:
        raise LoadError(f"OpenRouter returned HTTP {response.status_code}")
    payload = response.json()
    vectors = [row["embedding"] for row in sorted(payload.get("data", []), key=lambda row: row["index"])]
    if len(vectors) != len(texts) or any(len(vector) != DIMENSIONS for vector in vectors):
        raise LoadError("OpenRouter returned the wrong number or size of vectors")
    print(f"embedded {len(texts)} texts, {payload.get('usage', {}).get('total_tokens', '?')} tokens", flush=True)
    return ["[" + ",".join(map(str, vector)) + "]" for vector in vectors]


def connect(url):
    # One short connection per step: Neon may drop one that idles during an embedding call.
    # Its PgBouncer pool can move us between servers, so no prepared statements.
    return psycopg.connect(url, prepare_threshold=None, connect_timeout=30)


def load_articles(url, articles, embed):
    with connect(url) as conn:
        conn.execute(SCHEMA.read_text(encoding="utf-8"))
        conn.execute("INSERT INTO workspaces (workspace_id, system_prompt) VALUES (%s, %s) "
                     "ON CONFLICT (workspace_id) DO NOTHING", (WORKSPACE, system_prompt()))
    # A separate transaction: the schema's ALTER TABLE locks out the app until commit, and this read can be slow.
    with connect(url) as conn:
        rows = conn.execute(
            """SELECT k.id, k.title, k.content, k.source_url,
                      array_agg(c.content ORDER BY c.position) FILTER (WHERE c.embedding IS NOT NULL)
               FROM knowledge k
               LEFT JOIN knowledge_chunks c ON c.workspace_id = k.workspace_id AND c.knowledge_id = k.id
               WHERE k.workspace_id = %s AND k.status = 'ready'
               GROUP BY k.workspace_id, k.id""", (WORKSPACE,)).fetchall()
    changed = changed_articles(articles, {row[0]: row[1:] for row in rows})
    print(f"articles: {len(changed)} to load, {len(articles) - len(changed)} unchanged", flush=True)
    for batch in in_batches(changed):
        chunks = [(a["id"], position, text) for a in batch for position, text in enumerate(article_chunks(a))]
        vectors = embed([text for _, _, text in chunks])
        with connect(url) as conn, conn.cursor() as cur:
            cur.executemany(
                """INSERT INTO knowledge (workspace_id, id, type, title, content, source_url, status)
                   VALUES (%s, %s, 'text', %s, %s, %s, 'ready')
                   ON CONFLICT (workspace_id, id) DO UPDATE SET type = 'text', title = EXCLUDED.title,
                       content = EXCLUDED.content, source_url = EXCLUDED.source_url, status = 'ready',
                       file_path = NULL, error = NULL, updated_at = NOW()""",
                [(WORKSPACE, a["id"], a["title"], a["summary"], a["source_url"]) for a in batch])
            cur.execute("DELETE FROM knowledge_chunks WHERE workspace_id = %s AND knowledge_id = ANY(%s)",
                        (WORKSPACE, [a["id"] for a in batch]))
            cur.executemany(
                "INSERT INTO knowledge_chunks (workspace_id, knowledge_id, position, content, embedding) "
                "VALUES (%s, %s, %s, %s, %s::halfvec)",
                [(WORKSPACE, *chunk, vector) for chunk, vector in zip(chunks, vectors)])


def load_nodes_and_edges(url, records, embed):
    with connect(url) as conn:
        migrate(conn)
    with connect(url) as conn:
        stored = {}
        for doc, src, src_type, relation, dst, dst_type, evidence in conn.execute(
                """SELECT e.doc_id, s.name, s.type, e.relation, d.name, d.type, e.evidence_text
                   FROM graph_edges e JOIN graph_nodes s ON s.id = e.src JOIN graph_nodes d ON d.id = e.dst"""):
            stored.setdefault(doc, {})[Entity(src, src_type), relation, Entity(dst, dst_type)] = evidence
    changed = changed_records(records, stored)
    print(f"graph: {len(changed)} articles to load, {len(records) - len(changed)} unchanged or unusable", flush=True)
    for start in range(0, len(changed), GRAPH_ARTICLES_PER_COMMIT):
        with connect(url) as conn:
            load_graph(conn, map(json.dumps, changed[start:start + GRAPH_ARTICLES_PER_COMMIT]))
    with connect(url) as conn:
        # Only nodes with an edge lead to an article. A node that lost its last edge must not be found any more.
        conn.execute(f"UPDATE graph_nodes SET embedding = NULL WHERE embedding IS NOT NULL AND id NOT IN {LINKED_NODES}")
        names = conn.execute(f"SELECT name, array_agg(id) FROM graph_nodes WHERE embedding IS NULL "
                             f"AND id IN {LINKED_NODES} GROUP BY name ORDER BY name").fetchall()
    print(f"graph: {len(names)} node names to embed", flush=True)
    for start in range(0, len(names), TEXTS_PER_REQUEST):
        batch = names[start:start + TEXTS_PER_REQUEST]
        vectors = embed([name for name, _ in batch])
        with connect(url) as conn, conn.cursor() as cur:
            cur.executemany("UPDATE graph_nodes SET embedding = %s::halfvec WHERE id = ANY(%s)",
                            [(vector, ids) for vector, (_, ids) in zip(vectors, batch)])


def dry_run(articles, records):
    usable = [r for r in records if r.get("status", "ok") == "ok"]
    chunks = [chunk for a in articles for chunk in article_chunks(a)]
    nodes = {normalize(Entity(e["name"], e["type"])) for r in usable for e in r["entities"]}
    found = {(*edge, r["source_url"]) for r in usable for edge in edges(r)}
    linked = {node for src, _, dst, _ in found for node in (src, dst)}
    names = {node.name for node in linked}
    characters = sum(map(len, chunks)) + sum(map(len, names))
    return {"articles": len(articles), "articles_with_graph": len({a["id"] for a in articles} & {str(r["id"]) for r in usable}),
            "chunks": len(chunks), "nodes": len(nodes), "nodes_with_an_edge": len(linked), "edges": len(found),
            "texts_to_embed": len(chunks) + len(names), "characters_to_embed": characters, "rough_tokens": characters // 4}


def run(args):
    articles, records = read_jsonl(args.articles), read_jsonl(args.graph)
    if args.dry_run:
        print(json.dumps(dry_run(articles, records), indent=1))
        return
    url, key = setting("DATABASE_URL"), setting("OPENROUTER_API_KEY")
    base_url = setting("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")
    model = setting("EMBEDDING_MODEL_NAME", EMBEDDING_MODEL)

    def embed(texts):
        return embed_texts(texts, key, base_url, model)

    load_articles(url, articles, embed)
    load_nodes_and_edges(url, records, embed)
    print("done")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Fill the app database with the MedlinePlus articles and graph")
    parser.add_argument("--articles", required=True)
    parser.add_argument("--graph", required=True)
    parser.add_argument("--dry-run", action="store_true", help="count the work without network or database")
    args = parser.parse_args(argv)
    logging.getLogger("psycopg").setLevel(logging.CRITICAL)  # its warnings show the host
    try:
        run(args)
    except LoadError as error:
        raise SystemExit(f"Stopped: {error}. Run again to resume.") from None
    except Exception as error:
        # The message is left out: database and HTTP errors can contain the host or the connection string.
        here = run.__code__.co_filename
        line = [frame.lineno for frame in traceback.extract_tb(error.__traceback__) if frame.filename == here][-1]
        state = getattr(error, "sqlstate", None)
        raise SystemExit(f"Stopped: {type(error).__name__}{f' {state}' if state else ''} at line {line} of "
                         f"{Path(__file__).name}. Run again to resume.") from None


if __name__ == "__main__":
    main()
