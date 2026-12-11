# Changelog

## 0.3.4

- Extract unique explicitly labelled French agreement identifiers directly from OCR, retaining the actual source page and quotation.
- Reject conflicting labelled identifiers; add regression tests for wrong-page model output and source-line retries.
- Record the unsuccessful v0.3.3 French procurement rerun. Validate the fix on four French and four English synthetic procurement cases; record field errors and repeated-audit timings.

## 0.3.3

- Recover unambiguous French punctuation-spacing differences from the original OCR text.
- Retry failed French evidence selection with numbered source lines, preserving quotation, page and value checks.
- Include the document, field and both attempt errors in rejected extractions.
- Document the v0.3.2 bilingual results and French procurement failures.

## 0.3.2

- Add French OCR configuration, document headings and reference validation.
- Normalize French decimal and currency formats while retaining source quotations.
- Add a French procurement corpus, paired EN/FR questions and OCR/language-specific evaluation metrics.
- Version extraction snapshots and isolate demo data by release.

## 0.3.1

- Normalize duplicated agreement references when supported by OCR evidence.
- Version the extractor to prevent reuse of outdated snapshots.
- Add four regression tests for reference normalization.

## 0.3.0

- Persist extraction snapshots and audit reports.
- Add document matching, review notes and evidence-backed corrections.
- Add the audit workspace, offline demo, challenge dataset and deployment scripts.

## 0.2.1

- Normalize monetary values and add document-specific extraction constraints.
- Recover document heading evidence and retry invalid extractions once.

## 0.2.0

- Add structured procurement extraction and deterministic reconciliation.

## 0.1.0

- Add document ingestion, OCR, structured financial extraction and local RAG.
