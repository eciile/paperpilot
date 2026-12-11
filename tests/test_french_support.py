"""French procurement validation on synthetic, gold-derived fixtures (no model calls)."""
from copy import deepcopy
from decimal import Decimal
from pathlib import Path
import json
import unicodedata

import pytest
from pydantic import ValidationError
from paperpilot.localized_numbers import parse_decimal, evidence_numbers
from paperpilot.procurement import (
    ProcurementDocument, ProcurementOllama, NumberFact, heading_evidence,
    normalize_model_output, validate_document, validate_fact, audit_documents,
)
from paperpilot.ocr_dependencies import get_ocr_engine
from paperpilot.extraction_schemas import FinancialDocumentExtractionV1
from paperpilot.rag_service import tokens
from paperpilot.workspace import validate_snapshot_data

ROOT = Path(__file__).resolve().parents[1] / 'benchmark' / 'french'

def load(name):
    return json.loads((ROOT / name).read_text(encoding='utf-8'))

CASES = load('cases.json')
PAGES = load('ocr_reference.json')
FIXTURES = load('gold_extraction_fixtures.json')


def pages_for(filename):
    return {int(n): text for n, text in PAGES[filename].items()}


def fake_engine(*outputs):
    engine = ProcurementOllama(); requests = []
    def post(path, payload):
        requests.append(payload)
        return {'message': {'content': json.dumps(outputs[len(requests)-1], ensure_ascii=False)}}
    engine.post = post
    return engine, requests


@pytest.mark.parametrize('formatted,expected', [
    ('1250.50', '1250.50'), ('1250,50', '1250.50'), ('1 250,50', '1250.50'),
    ('1\u00a0250,50', '1250.50'), ('1\u202f250,50', '1250.50'), ('1 250 000,50', '1250000.50'),
    ('2,5', '2.5'), ('1,250', '1.250'), ('1 250', '1250'),
])
def test_french_decimal_formats(formatted, expected):
    assert parse_decimal(formatted, french=True) == Decimal(expected)


@pytest.mark.parametrize('formatted', ['1 25,50', '1,250.50', '1.250,50', '1,2,3', '1  250,50', '-5', '2 ou 3'])
def test_ambiguous_malformed_amounts_rejected(formatted):
    with pytest.raises(ValueError):
        parse_decimal(formatted, french=True)


def test_comma_three_places_requires_clear_locale():
    with pytest.raises(ValueError, match='Ambiguous'):
        parse_decimal('1,250')
    assert parse_decimal('1 250,500') == Decimal('1250.5')


@pytest.mark.parametrize('quote,wrong', [
    ('Total HT : 1 250,50 EUR', '250.50'),
    ('Total HT : 1 250,50 EUR', '1'),
    ('Total HT : 1,250.50 EUR', '250.50'),
    ('Total HT : 1 25,50 EUR', '25.50'),
    ('Total HT : -1250,50 EUR', '1250.50'),
    ('Référence : FAC-1250', '1250'),
])
def test_evidence_does_not_accept_numeric_fragments(quote, wrong):
    with pytest.raises(ValueError, match='Numeric value absent'):
        validate_fact(NumberFact(page=1, quote=quote, value=wrong), {1:'FACTURE\n'+quote})


def test_evidence_accepts_amount_followed_by_punctuation():
    assert list(evidence_numbers('Total HT : 1 250,50.', french=True)) == [Decimal('1250.50')]


@pytest.mark.parametrize('heading,kind', [('FACTURE','invoice'), ('BON DE COMMANDE','purchase_order'), ('CONTRAT FOURNISSEUR','supplier_agreement'), ('CONTRAT DE FOURNITURE','supplier_agreement'), ('CONVENTION FOURNISSEUR','supplier_agreement')])
def test_french_heading_evidence(heading, kind):
    assert heading_evidence({1:heading, 2:heading}) == (kind, {'page':1, 'quote':heading})


def test_conflicting_headings_do_not_choose_a_type():
    assert heading_evidence({1:'FACTURE\nBON DE COMMANDE'}) == (None,None)


@pytest.mark.parametrize('case', CASES, ids=[c['case'] for c in CASES])
def test_french_gold_fixtures_through_real_validation_and_audit(case):
    records = []
    for i, key in enumerate(('invoice','order','contract'), 1):
        filename = case[key]; raw = FIXTURES[filename]; pages = pages_for(filename)
        engine, requests = fake_engine(raw)
        doc = engine.extract(pages)
        validate_snapshot_data(doc, pages)
        assert engine.last_attempts == 1
        assert requests[0]['format']['properties']['kind']['const'] == doc.kind
        if key == 'contract':
            assert doc.invoice_reference is None and doc.agreement_reference.page == 2
            assert requests[0]['format']['properties']['items']['maxItems'] == 0
        expected = case['expected_extractions'][key]
        for field, value in expected.items():
            if field == 'items':
                assert len(doc.items) == len(value)
                for item, gold_item in zip(doc.items, value, strict=True):
                    for attr, expected_value in gold_item.items():
                        observed = getattr(item, attr).value
                        assert observed == (Decimal(expected_value) if attr in {'quantity','unit_price'} else expected_value)
            elif field == 'kind':
                assert doc.kind == value
            else:
                observed = getattr(doc, field)
                assert (observed.value if observed else None) == (Decimal(value) if value is not None and field in {'net_total','payment_days'} else value)
        # French source quotations and original page IDs survive canonicalization.
        assert doc.kind_evidence.quote in pages[1]
        if doc.items:
            assert doc.items[0].unit_price.quote == raw['items'][0]['unit_price']['quote']
        records.append(dict(document_id=i,ocr_result_id=i,filename=filename,data=doc.model_dump(mode='json')))
    result = audit_documents(*records)
    assert result['line_comparison_performed'] and result['payment_duration_comparison'] is not None
    assert Decimal(result['invoice_total']) == Decimal(case['invoice_net'])
    assert Decimal(result['order_total']) == Decimal(case['order_net'])
    assert not any(x.endswith('_line_total_unverified') for x in result['unverified'])
    expected_findings = {(x['kind'], x['sku']): x for x in case['expected_finding_values']}
    assert {(f['kind'],f['sku']) for f in result['findings']} == set(expected_findings)
    for finding in result['findings']:
        gold = expected_findings[finding['kind'],finding['sku']]
        for key in ('actual','expected'):
            if finding['kind'] in {'quantity_mismatch','unit_price_mismatch','payment_duration_mismatch'}:
                assert Decimal(finding[key]) == Decimal(gold[key])
            else:
                assert finding[key] == gold[key]
        for source in finding['sources']:
            assert source['excerpt'] in pages_for(source['filename'])[source['page_number']]


@pytest.mark.parametrize('label', ['Référence facture', 'N° de facture', 'Référence de la facture', 'Facture n°'])
def test_french_competing_invoice_reference_not_erased(label):
    filename = CASES[0]['contract']; pages = pages_for(filename); raw = deepcopy(FIXTURES[filename])
    pages[2] += f'\n{label} : FAC-999'
    engine, requests = fake_engine(raw, raw)
    with pytest.raises(ValueError, match='Agreement reference cannot'):
        engine.extract(pages)
    assert len(requests) == 2
    raw['invoice_reference'] = {'value':'FAC-999','page':2,'quote':f'{label} : FAC-999'}
    engine, _ = fake_engine(raw)
    assert engine.extract(pages).invoice_reference.value == 'FAC-999'


def test_manual_correction_cannot_use_contract_quote_as_invoice_reference():
    filename = CASES[0]['contract']; pages = pages_for(filename)
    doc = ProcurementDocument.model_validate(normalize_model_output(FIXTURES[filename], pages))
    raw = doc.model_dump(mode='json'); raw['invoice_reference'] = raw['agreement_reference']; raw['agreement_reference'] = None
    with pytest.raises(ValueError, match='invoice reference'):
        validate_snapshot_data(ProcurementDocument.model_validate(raw), pages)


def test_euro_symbol_requires_real_evidence():
    filename = CASES[3]['invoice']; pages = pages_for(filename); raw = deepcopy(FIXTURES[filename])
    data = normalize_model_output(raw, pages)
    assert data['currency']['value'] == 'EUR' and data['currency']['quote'] == 'Devise : €'
    raw['currency']['quote'] = 'FACTURE'
    with pytest.raises(ValueError, match='Text value absent'):
        normalize_model_output(raw, pages)


def test_monetary_currency_conflicts_in_output_and_source():
    filename = CASES[0]['invoice']; pages = pages_for(filename); raw = deepcopy(FIXTURES[filename])
    raw['net_total']['value'] = '2 550,00 USD'
    with pytest.raises(ValueError, match='currency'):
        normalize_model_output(raw, pages)
    raw['net_total']['value'] = '2550.00'; raw['net_total']['quote'] = 'Total HT : 2 550,00 USD'
    pages[1] = pages[1].replace('Total HT : 2 550,00 EUR', raw['net_total']['quote'])
    with pytest.raises(ValueError, match='currency contradicts'):
        validate_document(ProcurementDocument.model_validate(normalize_model_output(raw, pages)), pages)


def test_ocr_language_setting(monkeypatch):
    get_ocr_engine.cache_clear()
    try:
        monkeypatch.setenv('PAPERPILOT_OCR_LANG', 'fr')
        assert get_ocr_engine().name.endswith(':fr')
        get_ocr_engine.cache_clear(); monkeypatch.delenv('PAPERPILOT_OCR_LANG')
        assert get_ocr_engine().name.endswith(':en')
        get_ocr_engine.cache_clear(); monkeypatch.setenv('PAPERPILOT_OCR_LANG', 'en+fr')
        with pytest.raises(ValueError, match='en or fr'):
            get_ocr_engine()
    finally:
        get_ocr_engine.cache_clear()


def test_french_legacy_financial_schema_normalization():
    doc = FinancialDocumentExtractionV1(document_type='invoice', currency='EUR', subtotal='1 250,50 EUR', tax='250,10', total='1\u202f500,60 €')
    assert doc.subtotal == Decimal('1250.50') and doc.tax == Decimal('250.10') and doc.total == Decimal('1500.60')
    with pytest.raises(ValidationError):
        FinancialDocumentExtractionV1(document_type='invoice', currency='EUR', total='1,250')


def test_unicode_lexical_tokens_are_canonical():
    assert tokens('Équipements Rhône') == tokens(unicodedata.normalize('NFD','Équipements Rhône'))
