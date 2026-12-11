# French document evaluation

The existing live benchmarks used English source documents. Version 0.3.2 adds French headings and labels, French decimal formatting, explicit euro-symbol support, Unicode-normalized evidence checks and configurable OCR (`en` or `fr`). The LLM still returns canonical JSON and the original source quotations. Calculations use `Decimal`.

PaddleOCR PP-OCRv6 supports French and English with its multilingual model ([OCR configuration documentation](https://www.paddleocr.ai/latest/en/version3.x/pipeline_usage/OCR.html)). The same Qwen2.5 7B and BGE-M3 models are used. The existing generic financial extraction schema also accepts unambiguous French formatted amounts, but it does not provide the procurement adapter's field-level source validation.

## Corpus

`benchmark/french/` contains 12 fictional procurement PDFs, 16 pages and four cases. One invoice has only a raster image with mild skew and blur. Documents include accented names, similar supplier names, multiple line items, euro symbols, decimal commas, fractional quantities and superseded payment terms. These are development fixtures, not a representative sample of real French invoices.

| Case | Expected finding | Invoice net | Order net |
|---|---|---:|---:|
| Atelier de la Loire | None | 2550.00 EUR | 2550.00 EUR |
| Ateliers de Loire Services | Quantity mismatch | 944.00 EUR | 815.60 EUR |
| Équipements Rhône | Unit price and payment duration mismatches | 3023.25 EUR | 2976.75 EUR |
| Équipements Rhône Services | Order item missing from invoice | 1262.10 EUR | 1445.30 EUR |

The last invoice has no explicit payment starting event. Matching stated durations must not imply matching due dates.

- `cases.json`: expected extracted fields, absent fields, line items, totals and findings.
- `ocr_reference.json`: page-level reference text from document generation (not a model result).
- `gold_extraction_fixtures.json`: gold-derived mock structured outputs used to test normalization and validation, including deliberately duplicated agreement references. Never use these as model predictions.
- `questions.json`: 20 question intents, each asked in English and French (40 questions).
- `../challenge/questions_bilingual.json`: matched English/French questions about the existing 12 English challenge documents. This does not replace the original `challenge/questions.json`.

The four document-language/question-language groups have 20 questions each, 16 answerable and four unanswerable. Each translation pair has identical evidence-page annotations and equivalent answer intent. The two corpora contain different documents, so language effects cannot be isolated perfectly across source languages; within each corpus, paired queries allow a more direct question-language comparison.

## Run with live models

Stop the current server. Use a fresh database and storage directory, separate from the English benchmark and personal files:

```bash
cd ~/projects/paperpilot
source .venv/bin/activate
mkdir -p .french-run
export PAPERPILOT_DATABASE_URL="sqlite:///$PWD/.french-run/paperpilot.db"
export PAPERPILOT_STORAGE_DIR="$PWD/.french-run/documents"
export PAPERPILOT_OCR_LANG=fr
bash run-local.sh
```

If `.french-run` already contains prior evaluation data, use a different fresh directory for a new cold run. The OCR setting is read when the engine initializes; restart the server to change it. Existing OCR records are intentionally reused by the benchmark, so a fresh evaluation database is needed when comparing OCR settings. Live Ollama must be reachable at the configured URL.

In another terminal, with the virtual environment active:

```bash
python benchmark/run_benchmark.py --dataset benchmark/french \
  --ocr-metrics --answers --output french-rag-results.json

python benchmark/run_procurement_benchmark.py --dataset benchmark/french \
  --workspace --baseline french-rag-results.json \
  --output french-procurement-results.json

python benchmark/run_benchmark.py --dataset benchmark/challenge \
  --questions questions_bilingual.json --answers \
  --output english-bilingual-results.json

python benchmark/summarize_bilingual.py french-rag-results.json \
  english-bilingual-results.json --output bilingual-summary-results.json
```

The English paired-question run uses the same server configuration to keep the OCR/model stack consistent. Searches are scoped to the document IDs of the selected corpus. To compare the `en` and `fr` OCR configurations separately, use different fresh databases and record the engine identifier; do not score stale OCR from a different configuration.

The original English benchmarks and their result files are preserved. For regression testing of English procurement after this version, run the procurement runner on `benchmark/challenge` using `english-bilingual-results.json` as its baseline. This is optional and is separate from the French benchmark.

## Metrics and interpretation

- OCR CER and WER: document-level Levenshtein edits divided by reference character or word count; aggregate scores are micro-averages over the corpus. NFC and collapsed whitespace are used; accents, punctuation, case and reading order remain significant. Actual OCR text and engine configuration are recorded. Reading-order changes can raise these scores even if all words are recognized.
- Retrieval: mean evidence-page Recall@k and first relevant chunk MRR@k by language pair and strategy. Only answerable questions contribute.
- Generation: answer/abstention status, abstention accuracy, citation recall (answerable questions) and citation precision (responses with citations). A correct source ID does not prove that the answer is factual or complete.
- Manual correctness: set `answer_correct_manual` to `true` or `false` on every answerable response after checking the actual answer, units, document identity and supporting text. Incomplete comparisons and false abstentions are incorrect. Set `answer_language_correct_manual` to `true` or `false` after checking the requested language; numeric-only answers can be language-neutral if sufficient, and original quotes may remain in the document language. Do not mark an absent answer as language-correct. Rerun `summarize_bilingual.py` after grading. Manual metrics remain null until all answerable responses in that group are graded.
- Procurement: completed comparisons, case matches, field exact match, absent-field accuracy, finding-value accuracy, precision/recall/F1 and request latency. Text exact-match can penalize valid paraphrases. Failed requests count as failed field checks rather than actual semantic accuracy measurements. Review results individually.

The historical English live results are in [EVALUATION.md](EVALUATION.md). The French gold-derived fixture tests exercise the normalizer, source checks and reconciliation engine. A benchmark integration test exercises upload, OCR persistence, indexing, search, RAG response handling and the cold/warm procurement API with test doubles. The full v0.3.2 suite passed 197 tests, with two optional integration tests skipped. They do not measure OCR recognition, BGE-M3 retrieval or Qwen generation accuracy. These tests are separate from the live results below.

## Live bilingual baseline (v0.3.2)

The following aggregate measurements come from a local run with Qwen2.5 7B, BGE-M3 and PaddleOCR in the French configuration. The English and French challenge sets contain 12 documents each. The 80 questions include 64 answerable questions and 16 unanswerable questions. Each pair is named by document language, then question language.

| Pair | Lexical Recall@5 | Dense Recall@5 | Hybrid Recall@5 | Lexical MRR@5 | Dense MRR@5 | Hybrid MRR@5 |
|---|---:|---:|---:|---:|---:|---:|
| EN–EN | 100% | 96.88% | 100% | 0.844 | 0.969 | 0.938 |
| EN–FR | 100% | 93.75% | 100% | 0.755 | 0.906 | 0.875 |
| FR–EN | 87.50% | 96.88% | 100% | 0.651 | 0.865 | 0.875 |
| FR–FR | 100% | 96.88% | 100% | 0.802 | 0.896 | 0.891 |

| Pair | Answer-status accuracy | Abstention accuracy | Citation recall | Citation precision | Mean RAG latency |
|---|---:|---:|---:|---:|---:|
| EN–EN | 95% | 100% | 90.63% | 84.44% | 2.77 s |
| EN–FR | 100% | 100% | 100% | 73.13% | 3.49 s |
| FR–EN | 100% | 100% | 87.50% | 81.25% | 2.78 s |
| FR–FR | 100% | 100% | 90.63% | 78.13% | 3.06 s |

The OCR runner reported CER and WER of 0 on the 12 French synthetic documents. The runner compares the actual indexed OCR result with the reference text and preserves accents, case, punctuation and reading order after whitespace normalization. These aggregate results do not establish OCR accuracy on real-world scans. The uploaded report contains per-document OCR text, engine identifiers and edit counts for all 12 documents, including the raster-only invoice. The 79/80 correct answer statuses do not imply 79 correct factual answers; see the review below.

### French procurement failure and v0.3.3

All four v0.3.2 French audits returned HTTP 422 (`Evidence quotation not found on stated OCR page`) after two attempts. No comparisons completed; all four expected findings were missed. The mean request time was 35.08 s. The zero field scores result from failed requests, not a direct measurement of individual extracted values.

Version 0.3.3 keeps source validation strict. If a French quotation differs only in conventional punctuation spacing or apostrophe style, it can be restored from a unique contiguous block on the stated page. If a quotation or item block still fails, the second extraction attempt selects one-based OCR line ranges; Python copies the original text from those ranges. The ranges must be on the stated page, narrow for individual facts and inside the associated item block. Numeric and text values still have to appear in the evidence. Neither repair changes numbers or moves evidence to another page automatically. The new errors identify the document and field and retain both attempt errors. Source-line selection does not prove semantic correctness or completeness.

The v0.3.3 suite passed 223 tests (two optional integration tests skipped), including line-selection retries for all 12 French PDFs with gold-derived model outputs, invalid and ambiguous evidence rejection and API diagnostics. The v0.3.3 live rerun still failed all four contracts (mean request time 36.46 s). Both attempts identified `agreement_reference` on page 1, but the explicit identifier is on page 2 in each fixture. The second attempt failed text-value validation after selecting a source span. No comparisons completed; repeating the run also failed all four cases, so no warm-cache speedup was measured.

Version 0.3.4 extracts an unambiguous, explicitly labelled agreement identifier from the original OCR lines in French supplier agreements. It records the actual page and quote (or line coordinates on span retries), leaves other facts unchanged and rejects conflicting identifiers. The rule is deliberately limited to standalone labelled identifiers; it is not a general reference extraction algorithm. Twelve regression tests cover both model output formats, all four French contract layouts, ambiguity, missing labels and scope. The complete suite passed 235 tests with two optional integration tests skipped. Live validation is recorded below. Reuse the same French evaluation database and RAG report for the targeted rerun:

```bash
python benchmark/run_procurement_benchmark.py --dataset benchmark/french \
  --workspace --baseline french-rag-results.json \
  --output french-procurement-v034.json
```

The extractor version change prevents reuse of older extraction snapshots. OCR and RAG are unchanged. Keep the v0.3.2 and v0.3.3 reports for comparison. After a successful cold run, repeat with `--output french-warm-v034.json` to measure reuse; the warm run is not an independent accuracy test. The French corpus is a development benchmark, not an independent test of generalization.

## Regenerate

The synthetic PDFs are already included. Only regenerate intentionally, since file fingerprints may differ between dependency versions:

```bash
python -m pip install -e '.[benchmark]'
python benchmark/generate_french.py
```

The generator uses ReportLab's installed Vera font for the raster-only invoice so accents and the euro symbol are rendered correctly. No font files are included in the repository.

## Current limits

English/French OCR configuration is not automatic language detection. The procurement adapter supports common explicit headings, comma decimals and correctly grouped space-separated amounts; ambiguous or unsupported formats need review. The basic financial extraction endpoint has weaker validation than procurement extraction. The RAG prompt asks for the question language, but actual answer-language adherence is imperfect in the reviewed responses. Cross-language contractual payment-basis equivalence is not inferred automatically. The UI is not translated. These tests are small and synthetic; they do not establish production accuracy.


## Final live procurement results (v0.3.4)

| Metric | English cold | French cold | French warm |
|---|---:|---:|---:|
| Completed cases | 4/4 | 4/4 | 4/4 |
| Non-null exact matches | 155/156 | 148/155 | 148/155 |
| Absent fields correct | 36/36 | 37/37 | 37/37 |
| Total field checks | 192 | 192 | 192 |
| Findings TP / FP / FN | 4 / 0 / 0 | 4 / 0 / 0 | 4 / 0 / 0 |
| Mean request time | 26.01 s | 29.92 s | 10.29 ms |
| Snapshot creations | 12 | 12 | 0 |
| Snapshot reuses | 0 | 0 | 12 |

The seven French mismatches are all `payment_basis`: the expected `réception de la facture` was returned as `à compter de la réception de la facture` (one with a trailing period). These are semantically equivalent in the cited clauses. The English mismatch is a missing `payment_basis` in challenge03_invoice.pdf. The audits flag unverified or differing payment starting events in fr03, fr04 and challenge03; the finding benchmark does not penalize these review flags. Exact-match metrics are retained unchanged. The warm run uses identical French snapshot IDs and structured data, and is not an independent accuracy experiment. The cold requests start from existing OCR text.

## Review of bilingual RAG answers (v0.3.2)

The saved responses were reviewed with AI assistance against the expected answers and source text. A strict content rubric requires both durations to be explicitly identified in comparisons, or an explicit statement that both share a specified duration. A lone number or equality without values is incomplete. Numerical amounts are compared by value, not display format. Language is evaluated separately: numbers and currency-only answers can be language-neutral; an absent answer fails. Citation metrics remain separate from content correctness. This is a single review, not an independent human annotation study.

| Pair | Complete factual answers | Answer language |
|---|---:|---:|
| EN-EN | 14/16 | 15/16 |
| EN-FR | 14/16 | 13/16 |
| FR-EN | 12/16 | 12/16 |
| FR-FR | 11/16 | 16/16 |

Overall: 51/64 answerable questions correct (79.69%), 56/64 language-correct (87.5%), and 16/16 correct abstentions. Including abstentions, 67/80 responses meet the content/status rubric. All 32 invoice-total and ordered-quantity questions were correct; 14/16 contract-duration questions and 5/16 comparison questions were correct. These are development-set results from v0.3.2, not a fresh RAG run on v0.3.4.

| Question ID | Error |
|---|---|
| fr007 | Single duration; does not explicitly compare both documents. |
| fr008 | Single duration; does not explicitly compare both documents. |
| fr017 | Single duration; does not explicitly compare both documents. |
| fr018 | Single duration; does not explicitly compare both documents. |
| fr021 | 60 instead of 45 days. |
| fr022 | 60 instead of 45 days. |
| fr027 | States difference but omits both durations. |
| fr028 | Contract duration 60 instead of 45 days. |
| fr037 | Single duration; does not explicitly compare both documents. |
| en008 | Contract duration 45 instead of 30 days. |
| en017 | States equality but omits both durations. |
| en028 | False abstention. |
| en037 | Contract duration 30 instead of 60 days. |

The graded reports and raw procurement results are in `benchmark/baselines/bilingual/`. Review labels do not modify model responses. To reproduce the language summary from the graded reports:

```bash
python benchmark/summarize_bilingual.py \
  benchmark/baselines/bilingual/french-rag-graded.json \
  benchmark/baselines/bilingual/english-bilingual-graded.json
```

The evaluation remains small, synthetic and used during development. Real-world generalization is not established.
