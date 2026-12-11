"""Evaluate procurement previews on already ingested v0.1 documents (stdlib only)."""
import argparse
import hashlib
import json
import time
from decimal import Decimal
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError

ROOT = Path(__file__).resolve().parent


NUMERIC = {'net_total', 'payment_days', 'quantity', 'unit_price'}


def equal_value(key, expected, actual):
    if expected is None or actual is None:
        return expected is actual
    if key in NUMERIC or key in ('quantity_mismatch','unit_price_mismatch','payment_duration_mismatch'):
        try:
            return Decimal(str(expected)) == Decimal(str(actual))
        except (ValueError, ArithmeticError):
            return False
    return ' '.join(str(expected).split()).casefold() == ' '.join(str(actual).split()).casefold()


def extraction_scores(case, result):
    """Gold fields only exist in the challenge set. Count omissions and nulls separately."""
    gold = case.get('expected_extractions')
    if gold is None:
        return None
    data_by_name = {r['filename']: r['data'] for r in (result or {}).get('extractions', [])}
    checks = []
    def add(document, field, expected, actual):
        checks.append(dict(document=document, field=field, expected=expected, actual=actual, correct=equal_value(field.rsplit('.',1)[-1], expected, actual)))
    for key, expected in gold.items():
        filename = case[key]
        actual = data_by_name.get(filename)
        if actual is None:
            # Missing document is a failed extraction, including absent optional fields.
            for field,value in expected.items():
                if field != 'items':
                    add(filename,field,value,None); checks[-1]['correct']=False
            add(filename,'item_skus',sorted(x['sku'].casefold() for x in expected['items']),None); checks[-1]['correct']=False
            for item in expected['items']:
                for field,value in item.items():
                    add(filename,f"{item['sku']}.{field}",value,None); checks[-1]['correct']=False
            continue
        for field,value in expected.items():
            if field == 'items': continue
            fact = actual.get(field)
            add(filename,field,value,fact.get('value') if isinstance(fact,dict) else fact)
        items = {x['sku']['value'].casefold():x for x in actual.get('items', [])}
        add(filename,'item_skus',sorted(x['sku'].casefold() for x in expected['items']),sorted(items))
        for item in expected['items']:
            found = items.get(item['sku'].casefold(),{})
            for field,value in item.items():
                add(filename,f"{item['sku']}.{field}",value,(found.get(field) or {}).get('value'))
    return checks


def finding_value_checks(case,result):
    if 'expected_finding_values' not in case:
        return None
    actual={(f['kind'],f.get('sku')):f for f in (result or {}).get('findings',[])}
    checks=[]
    for f in case['expected_finding_values']:
        observed=actual.get((f['kind'],f['sku']))
        correct=bool(observed and equal_value(f['kind'],f['actual'],observed.get('actual')) and equal_value(f['kind'],f['expected'],observed.get('expected')))
        checks.append({'expected':f,'actual':observed,'correct':correct})
    return checks


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--url', default='http://127.0.0.1:8000')
    p.add_argument('--baseline', default='full-results.json', help='Prior retrieval benchmark report containing document IDs')
    p.add_argument('--output', default='procurement-results.json')
    p.add_argument('--dataset', type=Path, default=ROOT)
    p.add_argument('--workspace', action='store_true', help='Use persisted workspace snapshots; may reuse earlier extractions')
    args = p.parse_args()
    root = args.dataset.resolve()

    def call(path, payload=None):
        data = json.dumps(payload).encode() if payload is not None else None
        req = Request(args.url.rstrip('/') + path, data=data, headers={'Content-Type':'application/json'})
        with urlopen(req, timeout=600) as response:
            return json.load(response)

    cases = json.loads((root/'cases.json').read_text())
    ids = json.loads(Path(args.baseline).read_text())['document_ids']
    # Verify all IDs refer to the exact synthetic files before calling the model.
    existing = {}; offset = 0
    while True:
        batch = call(f'/documents?offset={offset}&limit=50')['items']
        existing.update({d['document_id']: d for d in batch}); offset += len(batch)
        if len(batch) < 50: break
    for name in {c[k] for c in cases for k in ('invoice','order','contract')}:
        d = existing.get(ids.get(name))
        digest = hashlib.sha256((root/'documents'/name).read_bytes()).hexdigest()
        if not d or d['filename'] != name or d['sha256'] != digest:
            raise SystemExit(f'Baseline ID for {name} is missing or stale. Run the retrieval benchmark again.')
    rows = []
    tp=fp=fn=0
    for case in cases:
        payload={k+'_id':ids[case[k]] for k in ('invoice','order','contract')}
        expected={(f['kind'],f['sku']) for f in case['expected_line_findings']}
        if case['expected_payment_mismatch']: expected.add(('payment_duration_mismatch',None))
        start=time.perf_counter(); result=None; error=None
        try:
            result=call('/workspace/audits' if args.workspace else '/audit/procurement',payload)
        except HTTPError as exc:
            error=f'HTTP {exc.code}: {exc.read().decode(errors="replace")}'
        except (URLError,TimeoutError) as exc:
            error=str(exc)
        elapsed=(time.perf_counter()-start)*1000
        actual={(f['kind'],f.get('sku')) for f in result['findings']} if result else set()
        tp+=len(actual&expected); fp+=len(actual-expected); fn+=len(expected-actual)
        compared=bool(result and result['line_comparison_performed'] and result['payment_duration_comparison'] is not None)
        totals_correct=bool(result and result['invoice_total'] is not None and result['order_total'] is not None and Decimal(result['invoice_total'])==Decimal(str(case['invoice_net'])) and Decimal(result['order_total'])==Decimal(str(case['order_net'])))
        totals_verified=bool(result and not any(x.endswith('_line_total_unverified') for x in result['unverified']))
        field_checks=extraction_scores(case,result)
        value_checks=finding_value_checks(case,result)
        exact=compared and totals_correct and totals_verified and actual==expected and (value_checks is None or all(x['correct'] for x in value_checks))
        serialize=lambda xs: [{'kind':kind,'sku':sku} for kind,sku in sorted(xs,key=lambda x:(x[0],x[1] or ''))]
        row={'case':case['case'],'expected':serialize(expected),'actual':serialize(actual),'missing':serialize(expected-actual),'unexpected':serialize(actual-expected),'comparisons_completed':compared,'totals_correct':totals_correct,'totals_evidence_verified':totals_verified,'case_correct':exact,'latency_ms':elapsed,'error':error,'result':result}
        row['field_checks']=field_checks
        row['finding_value_checks']=value_checks
        rows.append(row)
        print(case['case'], 'PASS' if exact else 'REVIEW', f'{elapsed/1000:.2f}s', error or '',flush=True)
    precision=tp/(tp+fp) if tp+fp else None
    recall=tp/(tp+fn) if tp+fn else None
    summary={'cases':len(rows),'case_matches':sum(r['case_correct'] for r in rows),'completed_comparisons':sum(r['comparisons_completed'] for r in rows),'api_errors':sum(r['error'] is not None for r in rows),'true_positives':tp,'false_positives':fp,'false_negatives':fn,'finding_precision':precision,'finding_recall':recall,'finding_f1':2*tp/(2*tp+fp+fn) if 2*tp+fp+fn else None,'mean_latency_ms':sum(r['latency_ms'] for r in rows)/len(rows)}
    fields=[f for r in rows for f in (r['field_checks'] or [])]
    if fields:
        present=[f for f in fields if f['expected'] is not None]; absent=[f for f in fields if f['expected'] is None]
        summary['field_exact_match']=sum(f['correct'] for f in present)/len(present) if present else None
        summary['absent_field_accuracy']=sum(f['correct'] for f in absent)/len(absent) if absent else None
        summary['field_checks']=len(fields)
        values=[x for r in rows for x in (r['finding_value_checks'] or [])]
        summary['finding_value_accuracy']=sum(x['correct'] for x in values)/len(values) if values else None
    if args.workspace:
        extracted=[x for r in rows for x in (r['result'] or {}).get('extractions',[])]
        summary['snapshot_reuses']=sum(bool(x.get('cached')) for x in extracted)
        summary['snapshot_creations']=sum(not x.get('cached') for x in extracted)
    Path(args.output).write_text(json.dumps({'summary':summary,'workspace':args.workspace,'cases':rows},indent=2,ensure_ascii=False))
    print(json.dumps(summary,indent=2)); print('Saved',args.output)


if __name__=='__main__': main()
