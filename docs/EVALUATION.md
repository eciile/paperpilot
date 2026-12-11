# Evaluation notes

The historical baseline used Qwen2.5 7B (Q4_K_M), BGE-M3 and local PaddleOCR on an RTX 5060 system. These are development measurements, not claims of production accuracy. The v0.3.0 and v0.3.1 challenge runs are summarized below.

### Retrieval baseline (v0.1)

18 clean fictional procurement PDFs, 24 indexed chunks, 36 questions (30 answerable, six unanswerable). Retrieval metrics are computed over the 30 answerable questions.

| Method | Recall@1 | Recall@3 | Recall@5 | MRR@5 | Mean latency at k=5* |
|---|---:|---:|---:|---:|---:|
| Lexical | 38.33% | 91.67% | 98.33% | 0.650 | 11.63 ms |
| Dense | 83.33% | 96.67% | 100% | 0.953 | 33.73 ms |
| Hybrid | 50.00% | 100% | 100% | 0.800 | 34.59 ms |

\* Sequential requests on one local setup; latency varies with warm-up and caching. These are not controlled production benchmarks.

Dense retrieval ranked relevant evidence higher, while hybrid retrieval recovered all annotated pages at k=3 and helped with exact identifiers. Perfect recall on a small, clean synthetic corpus is not evidence of generalization.

### Why separate extraction and comparison?

The initial RAG generation run correctly selected answer/abstention status for 36/36 questions, but only 23/30 answerable questions had complete, correct answers under strict manual review. All six unanswerable questions were correctly abstained. Citation precision averaged 90% and citation recall 98.33% on the answerable questions; page-level citation matches did not guarantee entailment.

The model confused the invoiced quantity with the ordered quantity in one case and failed to complete all six invoice/agreement payment comparisons. This motivated independent extraction, explicit validation and deterministic comparison rather than asking the LLM to perform the audit.

### Procurement reliability (v0.2 → v0.2.1)

| Metric | Initial extraction | Normalization + retry + document constraints |
|---|---:|---:|
| Completed comparisons | 0/6 | 6/6 |
| API errors | 6 | 0 |
| Detected / expected discrepancies | 0/6 | 6/6 |
| False positives | 0 | 0 |
| Mean request latency | 17.84 s | 20.32 s |

Initial failures involved currency prefixes in decimal fields and malformed `"null"` line-item values. The update addressed those failures and passed the six original synthetic scenarios. The improved version was tuned on the same corpus; this is **in-sample functional validation**, not independent model evaluation. Failed requests and completed audits also have different workloads, so their latencies are not directly comparable.

See [benchmark documentation](../benchmark/README.md) and [historical run data](../benchmark/baselines/README.md).

### New challenge corpus (v0.3)

A separate set of 12 fictional documents / 16 pages, four supplier scenarios and 20 questions (16 answerable, four unanswerable) adds multi-line orders, similar supplier names, superseded payment terms, changed layouts and a mildly skewed raster-only invoice. Gold annotations cover extraction values, missing fields, line-item sets, evidence pages and discrepancy values. This corpus is still synthetic. The initial local v0.3.0 run reported:

| Retrieval | Recall@5 | MRR@5 | Mean latency |
|---|---:|---:|---:|
| Lexical | 100% | 0.745 | 9.48 ms |
| Dense | 100% | 0.938 | 44.61 ms |
| Hybrid | 100% | 0.875 | 29.06 ms |

All four procurement audits failed with HTTP 422 because the model repeatedly placed an agreement reference in the invoice reference field. No audit completed; discrepancy recall was 0%, precision undefined, and mean failed-request latency was 33.80 s. A repeat run also failed all four audits, so it did not establish warm-cache performance. Generation correctness has not yet been manually assessed. These figures are from local terminal summaries.

In v0.3.1, a narrowly scoped normalizer removes the duplicated invoice-reference fact only if both facts cite the same explicitly labelled agreement identifier, both quotations are verified, and no competing explicit invoice-reference label is found. Genuine invoice-reference facts are preserved; uncertain conflicts still require review. The correction is recorded in extraction diagnostics. Regression tests cover the observed failure pattern, and the live-model rerun completed all four challenge audits. The extractor version is bumped so older snapshots are not reused as current results; their history is retained. The challenge corpus is now a development regression set, not an independent holdout.

### Challenge procurement results (v0.3.1)

| Metric | v0.3.0 failed run | v0.3.1 cold | v0.3.1 warm |
|---|---:|---:|---:|
| Completed / matching cases | 0/4 | 4/4 | 4/4 |
| API errors | 4 | 0 | 0 |
| True / false positives | 0 / 0 | 4 / 0 | 4 / 0 |
| False negatives | 4 | 0 | 0 |
| Finding F1 | 0.000 | 1.000 | 1.000 |
| Annotated field checks | 192 | 192 | 192 |
| Field exact match | Not assessable | 100% | 100% |
| Absent-field accuracy | Not assessable | 100% | 100% |
| Finding-value accuracy | Not assessable | 100% | 100% |
| Snapshots created / reused | 0 / 0 reported | 12 / 0 | 0 / 12 |
| Mean audit request latency | 33.80 s (failed) | 28.06 s | 10.09 ms |

Local runs using Qwen2.5 7B and BGE-M3 on an RTX 5060 (8 GB VRAM), with the application in Ubuntu 24.04 / WSL2 and Ollama on Windows. The cold audit starts from existing OCR text; it does not include ingestion or OCR latency. The warm run reuses all 12 extraction snapshots, saving repeated LLM calls and reducing mean request latency from 28.06 s to 10.09 ms. This is not a model inference speedup or a production latency guarantee. Four paired cases on a small synthetic development corpus are insufficient to establish generalization. The challenge set informed the hotfix, and warm execution reuses the same extracted facts, so neither result is independent validation. The challenge figures are taken from local terminal summaries. Failed-request field scores are not measurements of semantic extraction accuracy.

Run the original and challenge benchmarks against an isolated live instance. For example, stop the regular live server and start a fresh test database:

```bash
mkdir -p .challenge-run
export PAPERPILOT_DATABASE_URL="sqlite:///$PWD/.challenge-run/paperpilot.db"
export PAPERPILOT_STORAGE_DIR="$PWD/.challenge-run/documents"
bash run-local.sh
```

In another terminal, with the virtual environment active:

```bash
python benchmark/run_benchmark.py --dataset benchmark/challenge \
  --answers --output challenge-rag-results.json
python benchmark/run_procurement_benchmark.py --dataset benchmark/challenge \
  --workspace --baseline challenge-rag-results.json \
  --output challenge-procurement-results.json
```

Repeat the procurement command with a different output filename to measure snapshot reuse on the same instance. The first run should use a fresh database; the second run is a warm-cache experiment, not an independent sample. Review generated answers manually and inspect failed evidence checks before drawing conclusions.

## French extension (v0.3.2)

The original live measurements above use English source documents and English/French questions. The French extension adds a new corpus and paired question variants for all four language combinations. See [French evaluation](FRENCH_EVALUATION.md). The earlier scores are unchanged; they are not French-document results.
