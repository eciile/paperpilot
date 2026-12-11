"""Exercise benchmark HTTP plumbing and persistence with explicit test doubles.

These are integration checks, not OCR, embedding or generation measurements.
"""
import hashlib
import io
import json
from pathlib import Path
import sys
from urllib.error import HTTPError
from urllib.parse import urlsplit

from benchmark import run_benchmark, run_procurement_benchmark
from paperpilot.main import app
from paperpilot.ocr_dependencies import get_ocr_engine
from paperpilot.ocr_engine import OcrLine, build_ocr_output
from paperpilot.procurement import ProcurementOllama
from paperpilot.rag_api import get_procurement_engine, get_rag_engine

ROOT = Path(__file__).resolve().parents[1] / 'benchmark' / 'french'


def test_french_benchmark_http_pipeline(client, monkeypatch, tmp_path):
    references = json.loads((ROOT/'ocr_reference.json').read_text(encoding='utf-8'))
    gold = json.loads((ROOT/'gold_extraction_fixtures.json').read_text(encoding='utf-8'))
    by_digest = {hashlib.sha256(p.read_bytes()).hexdigest(): references[p.name] for p in (ROOT/'documents').glob('*.pdf')}
    by_pages = {json.dumps(pages, sort_keys=True): gold[name] for name,pages in references.items()}

    class ReferenceOCR:
        name = 'test-fixture-ocr'
        def extract(self, path, *, content_type):
            pages = by_digest[hashlib.sha256(path.read_bytes()).hexdigest()]
            return build_ocr_output(OcrLine(line, 1, int(page)) for page,text in pages.items() for line in text.splitlines())

    class StubRag:
        model = 'test-embedding'
        def embed(self, texts):
            return [[1., 1.] for _ in texts]
        def answer(self, question, sources):
            return {'answer':'test fixture answer','citations':[sources[0]['chunk_id']]}

    engine = ProcurementOllama()
    engine.chat_model = 'test-extraction'
    calls = []
    def post(path, payload):
        calls.append(path)
        pages = json.loads(payload['messages'][1]['content'])
        return {'message': {'content': json.dumps(by_pages[json.dumps(pages, sort_keys=True)], ensure_ascii=False)}}
    engine.post = post
    app.dependency_overrides[get_ocr_engine] = ReferenceOCR
    app.dependency_overrides[get_rag_engine] = StubRag
    app.dependency_overrides[get_procurement_engine] = lambda: engine

    def urlopen(request, timeout):
        url = urlsplit(request.full_url)
        path = url.path + ('?' + url.query if url.query else '')
        response = client.request(request.get_method(), path, content=request.data, headers=dict(request.header_items()))
        if response.status_code >= 400:
            raise HTTPError(request.full_url,response.status_code,response.text,response.headers,io.BytesIO(response.content))
        return io.BytesIO(response.content)

    monkeypatch.setattr(run_benchmark.urllib.request, 'urlopen', urlopen)
    monkeypatch.setattr(run_procurement_benchmark, 'urlopen', urlopen)
    rag = tmp_path/'rag.json'; cold = tmp_path/'cold.json'; warm = tmp_path/'warm.json'
    monkeypatch.setattr(sys, 'argv', ['run_benchmark', '--dataset', str(ROOT), '--answers','--ocr-metrics','--output',str(rag)])
    run_benchmark.main()
    report = json.loads(rag.read_text())
    assert len(report['document_ids']) == 12 and len(report['answers']) == 40
    assert len(report['retrieval']) == 96
    assert report['ocr_summary']['documents'] == 12 and report['ocr_summary']['cer'] == 0
    assert set(report['language_summary']) == {'fr-en','fr-fr'}
    for path in (cold,warm):
        monkeypatch.setattr(sys, 'argv', ['run_procurement_benchmark', '--dataset', str(ROOT), '--workspace','--baseline',str(rag),'--output',str(path)])
        run_procurement_benchmark.main()
    first = json.loads(cold.read_text())['summary']; repeated = json.loads(warm.read_text())['summary']
    assert first['case_matches'] == 4 and first['true_positives'] == 4 and first['api_errors'] == 0
    assert first['snapshot_creations'] == 12 and first['field_exact_match'] == first['absent_field_accuracy'] == 1
    assert repeated['snapshot_reuses'] == 12 and repeated['snapshot_creations'] == 0 and len(calls) == 12
