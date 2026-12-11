# PaperPilot

PaperPilot is a local application for extracting information from documents, asking questions about their contents and comparing invoices with purchase orders and supplier agreements.

The project started as an OCR and structured extraction API. I extended it with RAG and a procurement review workflow to explore how local language models can be used for document processing without relying on them for financial calculations.

## Features

- PDF and image ingestion, duplicate detection and page-level OCR with PaddleOCR (English and French configuration).
- RAG with BGE-M3 embeddings, lexical and semantic search, reciprocal rank fusion and source citations. The system can abstain when evidence is insufficient.
- Structured LLM extraction with Pydantic validation, source quotations, English/French document labels, decimal normalization and corrective retries.
- Invoice, purchase order and agreement matching using supplier and order references; deterministic checks for quantities, prices, missing or unexpected items and payment durations.
- A browser workspace with saved extraction snapshots, audit history, source inspection, corrections and review notes.

## Quick demo

The demo uses fictional documents and precomputed extraction fixtures, so it does not require OCR or LLM models. Matching, reconciliation and persistence run normally.

With Python 3.11 or 3.12 on Linux or WSL2:

```bash
git clone https://github.com/eciile/paperpilot.git
cd paperpilot
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
bash scripts/run-demo.sh
```

Open [the audit workspace](http://127.0.0.1:8001/audit-ui). For example, the Cobalt Tools invoice contains 12 units while the corresponding purchase order specifies 10. The audit shows the discrepancy and the supporting text from both documents.

The demo stores its data separately in `.demo/v0.3.4/`. Previous demo versions and review notes remain on disk.

## Architecture

```mermaid
flowchart TD
    A[PDF / image] --> B[Ingestion and OCR]
    B --> C[Page chunks and embeddings]
    C --> D[Lexical / dense / hybrid search]
    D --> E[Local LLM question answering]
    E --> F[Answer with sources or abstention]
    B --> G[Structured extraction per document]
    G --> H[Normalize and validate evidence]
    H --> I[(Extraction snapshots)]
    I --> J[Document matching and reconciliation]
    J --> K[(Saved audit reports)]
    K --> L[Human review]
```

The backend uses FastAPI, SQLAlchemy, SQLite and Alembic. PaddleOCR handles text recognition; Qwen2.5 7B and BGE-M3 run locally through Ollama. The original financial extraction adapter uses LangChain, while the RAG and procurement adapters call the Ollama HTTP API directly.

I kept the retrieval index in SQLite with exact cosine similarity and token-based lexical search because the current collections are small. For procurement checks, documents are extracted independently and compared in Python using `Decimal` rather than asking the LLM to calculate discrepancies. Extraction snapshots are versioned so repeated audits can reuse the same data without running the model again.

## Run with real models

Ubuntu 24.04 / WSL2 is the environment used for local inference experiments. From the repository root:

```bash
sudo apt update
sudo apt install -y python3 python3-venv python3-pip build-essential \
  libgl1 libglib2.0-0t64 libgomp1
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip setuptools wheel
python -m pip install -e '.[dev,ocr,extraction]'
python -m pip install paddlepaddle==3.3.1
```

Start Ollama and download the models in the terminal where its CLI is installed:

```bash
ollama pull qwen2.5:7b
ollama pull bge-m3
```

Check that Ollama is reachable from the application environment:

```bash
curl http://127.0.0.1:11434/api/tags
bash run-local.sh
```

The startup script runs database migrations and starts the server. Open the [document library](http://127.0.0.1:8000), [audit workspace](http://127.0.0.1:8000/audit-ui) or [API documentation](http://127.0.0.1:8000/docs).

Upload documents, run OCR and procurement extraction, then select an invoice and confirm the suggested related documents. Saved audits retain their original evidence and extraction snapshots. Corrections create new snapshots rather than rewriting previous reports. Documents can also be indexed for RAG queries.

For Windows Ollama with WSL2, mirrored networking was used to make the host service available at localhost. A Linux Docker Compose recipe is also included but has not been tested end to end.

### Configuration

| Variable | Default |
|---|---|
| `PAPERPILOT_DATABASE_URL` | `sqlite:///./paperpilot.db` |
| `PAPERPILOT_STORAGE_DIR` | `data/documents` |
| `PAPERPILOT_OLLAMA_URL` | `http://127.0.0.1:11434` (startup script) |
| `PAPERPILOT_CHAT_MODEL` | `qwen2.5:7b` |
| `PAPERPILOT_EMBED_MODEL` | `bge-m3` |
| `PAPERPILOT_OCR_LANG` | `en` (`fr` for French configuration) |

### French documents

Set `PAPERPILOT_OCR_LANG=fr` before starting the server. PP-OCRv6 supports English and French; no additional LLM or embedding model is needed. The procurement adapter recognizes French document headings and common labels, normalizes values such as `1 250,50 EUR` to `Decimal("1250.50")`, and preserves the original quotation. Unsupported or ambiguous formats still require review. The interface remains in English.

Changing OCR configuration does not overwrite existing OCR results. Reprocess and reindex a document explicitly if required, or use a fresh evaluation database.

## Evaluation

I used small synthetic English and French procurement datasets to compare retrieval methods and test extraction and reconciliation. The bilingual RAG experiment uses 24 documents and 80 questions (40 paired question meanings), including 16 unanswerable questions.

| Document / question language | Dense MRR@5 | Hybrid MRR@5 | Complete factual answers | Answer language |
|---|---:|---:|---:|---:|
| EN-EN | 0.969 | 0.938 | 14/16 | 15/16 |
| EN-FR | 0.906 | 0.875 | 14/16 | 13/16 |
| FR-EN | 0.865 | 0.875 | 12/16 | 12/16 |
| FR-FR | 0.896 | 0.891 | 11/16 | 16/16 |

Hybrid retrieval recovered all annotated evidence at k=5 on these small collections, but the model produced complete, factually correct answers on only 51 of 64 answerable questions under a strict review. All 16 unanswerable questions were correctly rejected. The main errors involved confusing similar suppliers and incomplete comparisons. Numeric-only answers were treated as language-neutral; missing responses were counted as failures.

For procurement, I extract each document independently and compare the structured values in Python. The v0.3.4 live runs gave:

| | English | French |
|---|---:|---:|
| Completed cases | 4/4 | 4/4 |
| Non-null field exact match | 155/156 | 148/155 |
| Expected findings detected | 4/4 | 4/4 |
| Unexpected findings | 0 | 0 |
| Mean first audit request | 26.01 s | 29.92 s |

The seven French exact-match errors are longer versions of the annotated payment-start phrase; the English error is a missing payment-start field. Three audits flagged uncertain or differing payment start events. The results are provisional and require human review.

Reusing the 12 French extraction snapshots reduced mean audit request time from 29.92 s to 10.29 ms without new model calls. Neither timing includes OCR. The earlier English experiment showed a similar effect. These runs used Ollama on Windows and PaperPilot in WSL2 on an RTX 5060 system.

Both corpora informed development, so these results are regression measurements, not estimates of accuracy on unseen real documents. See [bilingual evaluation](docs/FRENCH_EVALUATION.md) for methods, failure analysis and reproduction commands, and [earlier evaluation notes](docs/EVALUATION.md) for the initial English experiments.

## Tests

```bash
python -m pip install -e '.[dev]'
python -m pytest -q
python -m alembic upgrade head
python -m alembic check
```

The v0.3.4 regression suite passed 235 tests, with two optional integration tests skipped. This includes the English baseline tests, French formatting and OCR evidence checks, source-line selection retries and benchmark API checks with model test doubles. GitHub Actions is configured to run tests and migration checks. Browser verification and the container build are separate checks.

## Limitations

This is a single-user local prototype, not an accounting or payment authorization system. Evidence checks cannot guarantee correct semantic attribution or complete extraction. Complex tables, degraded scans, ambiguous references, discounts and repeated SKUs may require manual review. French support covers common standalone headings and explicitly stated amounts; broader multilingual layouts and cross-language payment starting-event equivalence have not been validated. Payment durations are compared separately from their starting events; matching durations do not establish matching due dates.

The evaluation uses synthetic documents and a small retrieval index. Real-world accuracy, larger collections and concurrent use have not been evaluated. There is no authentication or production security hardening, so the application should not be exposed publicly.
