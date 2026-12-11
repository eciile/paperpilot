"""Evaluate PaperPilot's HTTP API (stdlib only), optionally by language and OCR quality."""
import argparse
import hashlib
import json
from pathlib import Path
import time
import urllib.error
import urllib.request

if __package__:
    from .evaluation_metrics import language_summary, ocr_scores, retrieval_summary
else:
    from evaluation_metrics import language_summary, ocr_scores, retrieval_summary

ROOT = Path(__file__).resolve().parent


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8'))


def question_metadata(q):
    return {key: q[key] for key in ('document_language', 'question_language', 'pair_id') if key in q}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--url', default='http://127.0.0.1:8000')
    p.add_argument('--k', type=int, default=5, choices=range(1, 21))
    p.add_argument('--answers', action='store_true')
    p.add_argument('--output', default='benchmark-results.json')
    p.add_argument('--dataset', type=Path, default=ROOT)
    p.add_argument('--questions', type=Path, default=Path('questions.json'), help='Question file, relative to dataset or absolute')
    p.add_argument('--ocr-metrics', action='store_true', help='Compare actual OCR against dataset/ocr_reference.json')
    a = p.parse_args(); root = a.dataset.resolve()
    questions = read_json(root / a.questions)
    files = sorted((root / 'documents').glob('*.pdf'))
    if not files or not questions or not any(q['evidence'] for q in questions):
        raise SystemExit('Dataset must contain PDFs and at least one answerable question.')
    file_names = {f.name for f in files}
    if len({q['id'] for q in questions}) != len(questions) or any(e['filename'] not in file_names for q in questions for e in q['evidence']):
        raise SystemExit('Invalid or duplicate question IDs, or unknown evidence filename.')
    references = read_json(root / 'ocr_reference.json') if a.ocr_metrics else None
    if references is not None and set(references) != file_names:
        raise SystemExit('OCR reference files do not match document corpus.')

    def call(path, method='GET', data=None, ctype='application/json'):
        if isinstance(data, dict):
            data = json.dumps(data).encode()
        req = urllib.request.Request(a.url.rstrip('/') + path, data=data, method=method, headers={'Content-Type': ctype})
        with urllib.request.urlopen(req, timeout=600) as r:
            return json.load(r)

    existing = {}; offset = 0
    while True:
        batch = call(f'/documents?offset={offset}&limit=50')['items']
        existing.update({d['sha256']: d for d in batch}); offset += len(batch)
        if len(batch) < 50:
            break
    ids = {}; ocr_rows = []
    for f in files:
        raw = f.read_bytes(); digest = hashlib.sha256(raw).hexdigest(); doc = existing.get(digest)
        if doc is None:
            boundary = 'PaperPilotBenchmark' + digest[:24]
            body = (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{f.name}"\r\nContent-Type: application/pdf\r\n\r\n').encode() + raw + f'\r\n--{boundary}--\r\n'.encode()
            doc = call('/documents/inspect', 'POST', body, 'multipart/form-data; boundary=' + boundary)
        if doc['filename'] != f.name:
            raise RuntimeError(f'Existing identical file has different filename: {doc}')
        did = doc['document_id']; ids[f.name] = did
        try:
            ocr = call(f'/documents/{did}/ocr')
        except urllib.error.HTTPError as e:
            if e.code != 404:
                raise
            ocr = None
        if not ocr or ocr['status'] != 'succeeded':
            # Reuse an existing successful OCR if available; otherwise perform OCR.
            try:
                index = call(f'/documents/{did}/index', 'POST')
            except urllib.error.HTTPError as e:
                if e.code != 422:
                    raise
                ocr = call(f'/documents/{did}/ocr', 'POST')
                index = call(f'/documents/{did}/index', 'POST')
        else:
            index = call(f'/documents/{did}/index', 'POST')
        if not index['page_provenance']:
            raise RuntimeError(f'Missing page provenance: {f.name}')
        if references is not None:
            ocr = call(f'/documents/{did}/ocr')
            if ocr['status'] != 'succeeded' or ocr['ocr_result_id'] != index['ocr_result_id']:
                raise RuntimeError(f'Cannot score OCR that differs from indexed result: {f.name}')
            pages = references[f.name]
            reference = '\n'.join(pages[n] for n in sorted(pages, key=int))
            observed = ocr.get('text') or ''
            ocr_rows.append(dict(filename=f.name, document_id=did, ocr_result_id=ocr['ocr_result_id'],
                engine=ocr['engine'], ocr_processing_ms=ocr['processing_time_ms'], observed_text=observed,
                **ocr_scores(reference, observed)))
        print(f'Indexed {f.name}: {index["chunk_count"]} chunks', flush=True)

    rows = []; answers = []
    for mode in ('lexical', 'dense', 'hybrid'):
        for q in questions:
            if not q['evidence']:
                continue
            payload = dict(question=q['question'], document_ids=list(ids.values()), mode=mode, k=a.k)
            t = time.perf_counter(); result = call('/search', 'POST', payload); elapsed = (time.perf_counter() - t) * 1000
            gold = {(e['filename'], e['page_number']) for e in q['evidence']}
            retrieved = [(s['filename'], s['page_number']) for s in result['sources']]
            hits = gold.intersection(retrieved)
            rows.append(dict(id=q['id'], category=q['category'], mode=mode,
                recall=len(hits) / len(gold), mrr=next((1/(i+1) for i,x in enumerate(retrieved) if x in gold),0),
                latency_ms=elapsed, sources=result['sources'], **question_metadata(q)))
        print('Completed', mode, flush=True)
    if a.answers:
        for q in questions:
            t = time.perf_counter()
            result = call('/rag/query', 'POST', dict(question=q['question'], document_ids=list(ids.values()), mode='hybrid', k=a.k))
            gold = {(e['filename'], e['page_number']) for e in q['evidence']}
            cited = {(s['filename'], s['page_number']) for s in result['sources']}
            answers.append(dict(id=q['id'], question=q['question'], expected_answer=q['expected_answer'],
                expected_evidence=q['evidence'], result=result, latency_ms=(time.perf_counter()-t)*1000,
                status_correct=result['status']==('answered' if gold else 'insufficient_evidence'),
                citation_recall=len(cited&gold)/len(gold) if gold else None,
                citation_precision=len(cited&gold)/len(cited) if cited else None,
                answer_correct_manual=None, answer_language_correct_manual=None, **question_metadata(q)))
            print('Answered', q['id'], flush=True)
    summary = retrieval_summary(rows)
    report = dict(k=a.k, document_ids=ids, summary=summary, retrieval=rows, answers=answers)
    by_lang = language_summary(questions, rows, answers)
    if by_lang:
        report['language_summary'] = by_lang
    if references is not None:
        ref_chars = sum(r['reference_chars'] for r in ocr_rows); ref_words = sum(r['reference_words'] for r in ocr_rows)
        report['ocr_summary'] = dict(documents=len(ocr_rows),
            cer=sum(r['char_edits'] for r in ocr_rows)/ref_chars if ref_chars else None,
            wer=sum(r['word_edits'] for r in ocr_rows)/ref_words if ref_words else None,
            normalization='NFC and collapsed whitespace; case, accents, punctuation and reading order retained')
        report['ocr'] = ocr_rows
    Path(a.output).write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding='utf-8')
    print(json.dumps(summary, indent=2))
    if by_lang:
        print('Language pairs (document-question):', json.dumps(by_lang, indent=2))
    if references is not None:
        print('OCR:', json.dumps(report['ocr_summary'], indent=2))
    print('Saved', a.output)


if __name__ == '__main__':
    main()
