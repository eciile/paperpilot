# Historical development measurements

These files are from the original **fictional** 18-document benchmark runs, before v0.3. They are retained for transparency, not asserted as current release results.

- `retrieval_k1.json`, `retrieval_k3.json`, `retrieval_k5.json`: raw local retrieval reports, each containing 90 retrieval requests (30 answerable questions × three strategies).
- `generation_k5_annotated.json`: original full-run retrieval and generation report, with `answer_correct_manual` and notes added after reviewing the answers. Six unanswerable questions are scored through `status_correct`, not answer correctness. All other results are retained.
- `procurement_summaries.json`: aggregate v0.2 and v0.2.1 results transcribed from the reported local terminal summaries. Full raw procurement case outputs were not provided for archival.

All documents are fictional and the corpus is small. The v0.2.1 reliability patch was developed in response to failures on this same dataset. Do not present these as held-out or production results. The new challenge corpus is separate and has no measured results yet.
