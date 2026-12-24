<div align="center">
<img src="frontend/public/favicon.svg" width="72" alt="">

# ViMed-GraphRAG

**Medical Q&A in Vietnamese, with links back to the source articles.**<br>
Searches 1,017 MedlinePlus topics by vector, keyword and knowledge graph.

[![CI](https://github.com/pnthang04/VIMED-GRAPHRAG/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/pnthang04/VIMED-GRAPHRAG/actions/workflows/ci.yml)
![Python 3.11](https://img.shields.io/badge/Python-3.11-3776ab)
![FastAPI](https://img.shields.io/badge/API-FastAPI-009688)
![pgvector](https://img.shields.io/badge/PostgreSQL-pgvector-4169e1)
![Render](https://img.shields.io/badge/deploy-Render-46e3b7)

[**Deploy**](docs/DEPLOY.md) · [Knowledge graph](docs/GRAPH.md) · [Evaluation](docs/EVAL.md) · [API](docs/API.md) · [Tiếng Việt](README.md)

<img src="docs/images/demo.gif" width="760" alt="A question asked in Vietnamese; the answer streams in with source numbers and MedlinePlus links">
</div>

> [!WARNING]
> This is a learning project that no medical expert has reviewed. It is for reference only and does not replace a doctor. Do not enter patient data.

The linked documents are in Vietnamese.

## What is inside

| | |
|---|---|
| **Chat page** | Chainlit. Streamed answers, a source number on each point, login with brute-force protection. |
| **Backend** | FastAPI. Understands follow-up questions and Vietnamese typed without diacritics, searches English sources, blocks medicine doses the sources do not state. |
| **Knowledge graph** | Qwen3.5-35B extracts relations from the articles. A relation is kept only with a verbatim evidence sentence. |
| **Evaluation** | 66 Vietnamese questions to compare RAG with GraphRAG, 338 gold relations to score the graph. |
| **Operations** | CI runs the whole stack within 512 MB of RAM and publishes the images, then Render updates itself. Optional LangSmith traces. |

## Run it in two minutes

You need Docker, Docker Compose v2 and an [OpenRouter](https://openrouter.ai) key.

```sh
cp .env.example .env            # fill in DB_PASSWORD, API_KEY, OPENROUTER_API_KEY
docker compose up --build -d
```

The chat page is at <http://127.0.0.1:8510> and Swagger at <http://127.0.0.1:8508/docs>. The library starts empty; add documents through the [API](docs/API.md): TXT, CSV, PDF with text, DOCX, XLSX.

## Results

**Finding the right article.** 60 Vietnamese questions, 6 passages retrieved for each:

| | RAG | GraphRAG |
|---|---:|---:|
| Right article ranked first | 96.7% | **98.3%** |
| Right article among the 6 passages | 100% | 100% |
| Every needed article among the 6 passages | 91.7% | **95.0%** |
| Right article first, typed without diacritics | 91.7% | 91.7% |

The graph is ahead by only one or two questions out of 60, too few to call it better. The step that helped most was rewriting each question as an English search query: before it, GraphRAG reached 91.7% on the first row.

**Relation extraction.** Scored on 20 randomly chosen MedlinePlus topics. Splitting long articles raised recall from 56.8% to 71.3%:

| Precision | Recall | Extracted relations | Gold relations |
|---:|---:|---:|---:|
| 85.0% | 71.3% | 373 | 338 |

The questions and labels were written by an AI model and **no medical expert checked them**. The same sets were used to find bugs and choose the design, so the scores are optimistic for new questions. Nothing here grades the content of the answers.

## How it works

```mermaid
flowchart LR
    Q["Question"] --> W["Rewrite as an<br/>English search query"]
    W --> V["Vector"]
    W --> K["Graph<br/>nearest nodes, one hop"]
    Q --> F["Full-text"]
    V --> R["Rank fusion, rerank<br/>keep 6 passages"]
    K --> R
    F --> R
    R --> L["DeepSeek V4 Flash<br/>writes the answer"]
    L --> D["Drop doses<br/>not in the sources"]
    D --> A["Answer<br/>with source numbers"]
```

- **The question is rewritten before the search.** "How is it treated?" after a question about asthma becomes "asthma treatment", so follow-ups and missing diacritics still find the right article.
- **Three searches that cover for each other.** Vectors match meaning, the graph links one condition to another, full-text serves Vietnamese documents and FAQs that you upload.
- **Only what the sources say.** The prompt asks for a source number after each point and a plain statement when the sources have no answer. The page lists only the articles that were cited.
- **No invented doses.** A sentence that states an amount of medicine not found in the sources is dropped before it is shown.
- **One database.** Articles, vectors, graph, conversations and costs all live in PostgreSQL, with no separate graph database.
- **Capped spending.** A question costs about 0.001 USD. There is a daily question limit, an answer length limit, and a record of the tokens and cost of every call.

## Data

| Articles | Passages | Relations | Articles in the graph |
|---:|---:|---:|---:|
| 1,017 | 2,364 | 4,603 | 296 |

The articles come from the [official MedlinePlus XML file](https://medlineplus.gov/xml.html) of 23 December 2026 and are not in this repository.

> Source: MedlinePlus, National Library of Medicine. Information from [MedlinePlus.gov](https://medlineplus.gov/).

The National Library of Medicine has not reviewed or endorsed this project.

## Limits

- **An answer can be wrong even when it cites a source.** Read the original article.
- The graph covers 296 of 1,017 articles so far and still misses many relations.
- The chat page has one shared account.
- The free server sleeps when idle, so the first question can take about a minute.
- Questions are sent to the model provider, and to LangSmith if it is enabled. Conversations are stored in the database.

## Credits

The backend and chat page grew out of APIChatbotLang, our team's chatbot project. `graph/openie.py` is adapted from GFM-RAG under Apache-2.0, see [NOTICE.md](NOTICE.md). The rest of the code has no license yet.
