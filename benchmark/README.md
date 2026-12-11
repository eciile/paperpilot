# PaperPilot synthetic benchmark v0.1

18 fictional PDF documents, 24 pages, six supplier cases; 30 answerable questions and six unanswerable questions. All documents are generated, not actual financial records. Keep these out of production accounting workflows.

## Run
Keep PaperPilot running with Ollama connected. Extract this folder as `benchmark` into your Linux project directory (or any convenient directory). From the project root:

```bash
source .venv/bin/activate
python benchmark/run_benchmark.py --output retrieval-results.json
python benchmark/run_benchmark.py --answers --output full-results.json
```

The script uploads documents through `/documents/inspect`, reuses files by SHA-256, runs OCR when needed, indexes each file and scopes searches to the benchmark document IDs. It reindexes on reruns. This modifies the connected application's database and storage; prefer a test instance. No project source changes or extra dependencies required. The second command repeats retrieval and additionally calls RAG for all 36 questions.

Metrics: mean page-level Recall@k, first relevant chunk MRR@k, mean HTTP latency in milliseconds. Multiple chunks from the same page do not inflate recall. Answerable questions only for retrieval metrics. Generation records answer/abstention status and page-level citation precision/recall. Manually assess answer correctness and whether citations actually support each claim; page matches alone are not proof. Raw responses are preserved. `cases.json` contains expected reconciliation findings for future tests (not evaluated by this runner).

Limitations: small, clean, templated English PDFs with French and English questions, no scanned/noisy documents or real user data. Results are baseline development measurements, not generalization or production quality estimates. Runtime depends on OCR/model loading and hardware; sequential modes are not a controlled latency comparison. The script has not been run against live PaperPilot here. Stop and inspect any HTTP error rather than interpreting incomplete results as a benchmark.

## v0.3 challenge corpus and workspace benchmark

The `challenge/` folder contains 12 separate fictional PDFs (16 pages), 20 annotated questions and four gold procurement cases. One invoice is raster-only with mild skew and compression; other changes include similar supplier names, multiple line items and superseded payment terms. The challenge set is not a real-world dataset. Gold annotations additionally cover literal field values, absent optional fields, SKU sets and expected discrepancy values.

Run against a fresh test instance as described in the root README:

```bash
python benchmark/run_benchmark.py --dataset benchmark/challenge --answers --output challenge-rag-results.json
python benchmark/run_procurement_benchmark.py --dataset benchmark/challenge --workspace --baseline challenge-rag-results.json --output challenge-procurement-results.json
```

The procurement runner supports the original stateless audit endpoint by default, or persistent `/workspace/audits` with `--workspace`. The workspace option can reuse earlier extraction snapshots. Record cold and warm runs separately. The challenge runner reports field exact-match (non-null fields and item-SKU sets), absent-field accuracy, finding-value accuracy and discrepancy metrics. Text values use case-folded whitespace-normalized exact matching; numeric values use Decimal equality. This strict metric can penalize semantically valid paraphrases. Missing documents fail their field checks, including expected null fields. Exact case matches require completed comparisons, verified totals and the expected finding set and values; they do not imply every extraction field is correct. Human review of source entailment is still required.

Regenerate documents only when needed: `python -m pip install -e '.[benchmark]'`, then `python benchmark/generate_challenge.py`. Regeneration can change PDF hashes across library versions; use the checked-in PDF files for comparisons with a previous run. The original `generate_dataset.py` is also included. The offline demo fixture is explicitly curated and must never be scored as live extraction output.

Historical measured results are in [baselines/](baselines/README.md) and [evaluation notes](../docs/EVALUATION.md).

## French and bilingual evaluation (v0.3.2)

See [bilingual evaluation](../docs/FRENCH_EVALUATION.md) for the new French corpus, paired English/French questions, OCR scoring and reproduction instructions. The v0.3.2 live bilingual retrieval and status results are documented there, along with the French procurement failures and v0.3.3 evidence-selection fix.
