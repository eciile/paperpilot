import json
import pytest
from paperpilot.procurement import ProcurementOllama, normalize_model_output, ProcurementDocument
from test_procurement import sample


def fake_engine(*outputs):
    engine = ProcurementOllama()
    calls = []
    def post(path, payload):
        calls.append(payload)
        return {'message': {'content': json.dumps(outputs[len(calls)-1])}}
    engine.post = post
    return engine, calls


@pytest.mark.parametrize('formatted', ['EUR 100', '100 EUR', '€100', '100'])
def test_amount_normalization(formatted):
    text, raw = sample('invoice')
    raw['items'][0]['unit_price']['value'] = formatted
    raw['net_total']['value'] = 'EUR 1000'
    engine, calls = fake_engine(raw)
    doc = engine.extract({1:text})
    assert doc.items[0].unit_price.value == 100
    assert doc.net_total.value == 1000
    assert len(calls) == 1
    assert doc.items[0].unit_price.quote == 'Unit price: 100'


def test_mismatched_currency_rejected():
    text, raw = sample('invoice')
    raw['items'][0]['unit_price']['value'] = 'USD 100'
    with pytest.raises(ValueError, match='currency'):
        normalize_model_output(raw, {1:text})


def test_retry_null_line_item():
    text, raw = sample('invoice')
    _, bad = sample('invoice')
    bad['items'][0]['quantity']['value'] = 'null'
    engine, calls = fake_engine(bad, raw)
    assert engine.extract({1:text}).items[0].quantity.value == 10
    assert engine.last_attempts == 2
    assert 'quantity.value' in calls[1]['messages'][-1]['content']


def test_missing_line_item_never_zeroed_or_dropped():
    text, raw = sample('invoice')
    raw['items'][0]['quantity']['value'] = 'null'
    engine, calls = fake_engine(raw, raw)
    with pytest.raises(ValueError, match='after 2 attempts'):
        engine.extract({1:text})
    assert len(calls) == 2


def test_agreement_scope_and_heading():
    text, raw = sample('supplier_agreement')
    raw['items'] = []
    raw['kind_evidence'] = None
    engine, calls = fake_engine(raw)
    doc = engine.extract({1:text})
    assert doc.kind_evidence.quote == 'SUPPLIER AGREEMENT'
    assert doc.items == []
    assert calls[0]['format']['properties']['items']['maxItems'] == 0


def test_retry_preserves_evidence_validation():
    text, raw = sample('invoice')
    raw['items'][0]['quantity']['value'] = '12'
    engine, calls = fake_engine(raw, raw)
    with pytest.raises(ValueError, match='Numeric value absent'):
        engine.extract({1:text})


def test_empty_invoice_rejected():
    text, raw = sample('invoice')
    raw['items'] = []
    engine, calls = fake_engine(raw, raw)
    with pytest.raises(ValueError, match='no complete line items'):
        engine.extract({1:text})


def agreement_duplicate():
    text, raw = sample('supplier_agreement')
    raw['items'] = []
    text += '\nAgreement reference: AGR-1'
    fact = {'value':'AGR-1','page':1,'quote':'Agreement reference: AGR-1'}
    raw['agreement_reference'] = dict(fact)
    raw['invoice_reference'] = dict(fact)
    return text, raw


def test_duplicate_agreement_reference_repaired_and_reported():
    text, raw = agreement_duplicate()
    engine, calls = fake_engine(raw)
    doc = engine.extract({1:text})
    assert doc.invoice_reference is None
    assert doc.agreement_reference.value == 'AGR-1'
    assert len(calls) == 1 and engine.last_normalizations
    assert raw['invoice_reference'] is not None


def test_real_invoice_reference_preserved():
    text, raw = agreement_duplicate()
    text += '\nInvoice reference: INV-1'
    raw['invoice_reference'] = {'value':'INV-1','page':1,'quote':'Invoice reference: INV-1'}
    engine, _ = fake_engine(raw)
    assert engine.extract({1:text}).invoice_reference.value == 'INV-1'
    assert not engine.last_normalizations


def test_competing_invoice_reference_requires_correction():
    text, raw = agreement_duplicate()
    text += '\nInvoice number: INV-1'
    engine, _ = fake_engine(raw, raw)
    with pytest.raises(ValueError, match='Agreement reference cannot'):
        engine.extract({1:text})


def test_duplicate_with_invalid_page_is_not_repaired():
    text, raw = agreement_duplicate()
    raw['invoice_reference']['page'] = 2
    engine, _ = fake_engine(raw, raw)
    with pytest.raises(ValueError, match='quotation not found'):
        engine.extract({1:text})
