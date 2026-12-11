"""OCR quotation recovery and line-selection retry; no live model calls."""
from copy import deepcopy

import pytest
from paperpilot.procurement import (
    EvidenceQuoteError, ProcurementDocument, expand_source_spans,
    iter_raw_facts, normalize, normalize_model_output, validate_document,
)
from test_french_support import FIXTURES, pages_for, fake_engine


def as_spans(raw, pages):
    """Gold-derived test helper, not a model response generator in production."""
    data = deepcopy(raw)
    for path, fact in iter_raw_facts(data):
        lines = pages[fact['page']].splitlines()
        matches = [(start + 1, end) for start in range(len(lines))
                   for end in range(start + 1, min(len(lines), start + 12) + 1)
                   if normalize('\n'.join(lines[start:end])) == normalize(fact['quote'])]
        if path.startswith('items.') and not path.endswith('.evidence'):
            index = int(path.split('.')[1])
            block = raw['items'][index]['evidence']['quote']
            block_lines = block.splitlines()
            blocks = [(i + 1, i + len(block_lines)) for i in range(len(lines))
                      if normalize('\n'.join(lines[i:i + len(block_lines)])) == normalize(block)]
            assert len(blocks) == 1
            matches = [(a, b) for a, b in matches if blocks[0][0] <= a <= b <= blocks[0][1]]
        assert len(matches) == 1, (path, fact, matches)
        fact['line_start'], fact['line_end'] = matches[0]
        del fact['quote']
    return data


def test_french_typography_restores_original_quotes():
    pages = pages_for('fr01_invoice.pdf')
    raw = deepcopy(FIXTURES['fr01_invoice.pdf'])
    for _, fact in iter_raw_facts(raw):
        fact['quote'] = fact['quote'].replace(' : ', ': ')
    engine, calls = fake_engine(raw)
    doc = engine.extract(pages)
    assert len(calls) == 1
    assert doc.net_total.quote == 'Total HT : 2 550,00 EUR'
    assert doc.items[0].unit_price.quote == 'Prix unitaire HT : 1 250,50 EUR'
    assert any('typography only' in s for s in engine.last_normalizations)


def test_typography_does_not_change_digits_or_search_other_pages():
    pages = pages_for('fr01_invoice.pdf')
    raw = deepcopy(FIXTURES['fr01_invoice.pdf'])
    raw['net_total'].update(value='2551', quote='Total HT: 2 551,00 EUR')
    with pytest.raises(EvidenceQuoteError, match=r'net_total \(page 1\)'):
        validate_document(ProcurementDocument.model_validate(normalize_model_output(raw, pages)), pages)
    raw = deepcopy(FIXTURES['fr01_invoice.pdf'])
    raw['net_total'].update(page=2, quote='Total HT: 2 550,00 EUR')
    with pytest.raises(EvidenceQuoteError, match=r'net_total \(page 2\)'):
        validate_document(ProcurementDocument.model_validate(normalize_model_output(raw, pages)), pages)


def test_typography_does_not_pick_ambiguous_line():
    pages = pages_for('fr01_invoice.pdf')
    raw = deepcopy(FIXTURES['fr01_invoice.pdf'])
    pages[1] += '\n' + raw['supplier']['quote']
    raw['supplier']['quote'] = raw['supplier']['quote'].replace(' : ', ': ')
    with pytest.raises(EvidenceQuoteError, match=r'supplier \(page 1\)'):
        validate_document(ProcurementDocument.model_validate(normalize_model_output(raw, pages)), pages)


@pytest.mark.parametrize('filename', sorted(FIXTURES))
def test_french_line_selection_retry(filename):
    pages = pages_for(filename)
    raw = deepcopy(FIXTURES[filename])
    bad = deepcopy(raw)
    bad['supplier']['quote'] = 'Supplier: ' + bad['supplier']['value']
    engine, calls = fake_engine(bad, as_spans(raw, pages))
    doc = engine.extract(pages)
    expected = validate_document(ProcurementDocument.model_validate(normalize_model_output(raw, pages)), pages)
    assert doc == expected
    assert engine.last_attempts == 2
    assert 'supplier (page 1)' in engine.last_validation_errors[0]
    assert len(calls) == 2
    assert 'line_start' in calls[1]['format']['$defs']['TextFact']['properties']
    assert 'quote' not in calls[1]['format']['$defs']['TextFact']['properties']
    assert any('copied OCR page' in s for s in engine.last_normalizations)
    # Evidence is copied from the original page, not returned free-form by Qwen.
    for _, fact in iter_raw_facts(doc.model_dump(mode='json')):
        assert fact['quote'] in pages[fact['page']]


@pytest.mark.parametrize('changes', [
    {'page': 99}, {'line_start': 0}, {'line_end': 999},
    {'line_start': True}, {'line_start': 2, 'line_end': 1},
    {'quote': 'Fournisseur : Atelier de la Loire'},
    {'line_start': 1, 'line_end': 4},
])
def test_invalid_line_selection_rejected(changes):
    pages = pages_for('fr01_invoice.pdf')
    spans = as_spans(FIXTURES['fr01_invoice.pdf'], pages)
    spans['supplier'].update(changes)
    with pytest.raises(EvidenceQuoteError, match='supplier'):
        expand_source_spans(spans, pages, [])


def test_source_selection_still_requires_numeric_value_evidence():
    pages = pages_for('fr01_invoice.pdf')
    raw = deepcopy(FIXTURES['fr01_invoice.pdf'])
    bad = deepcopy(raw)
    bad['supplier']['quote'] = 'Invented quotation'
    spans = as_spans(raw, pages)
    spans['items'][0]['quantity']['value'] = '999'
    engine, calls = fake_engine(bad, spans)
    with pytest.raises(ValueError, match=r'items.0.quantity .*Numeric value absent'):
        engine.extract(pages)
    assert len(calls) == 2


def test_source_selection_still_checks_item_block():
    pages = pages_for('fr01_invoice.pdf')
    raw = deepcopy(FIXTURES['fr01_invoice.pdf'])
    bad = deepcopy(raw)
    bad['supplier']['quote'] = 'Invented quotation'
    spans = as_spans(raw, pages)
    spans['items'][0]['quantity'] = deepcopy(spans['items'][1]['quantity'])
    engine, calls = fake_engine(bad, spans)
    with pytest.raises(ValueError, match=r'items.0.quantity .*same source row or block'):
        engine.extract(pages)
    assert len(calls) == 2


def test_identical_quantity_from_different_item_line_is_rejected():
    pages = pages_for('fr02_order.pdf')
    spans = as_spans(FIXTURES['fr02_order.pdf'], pages)
    assert spans['items'][0]['quantity']['value'] == spans['items'][1]['quantity']['value']
    spans['items'][0]['quantity'] = deepcopy(spans['items'][1]['quantity'])
    with pytest.raises(EvidenceQuoteError, match=r'items.0.quantity .*same source row or block'):
        expand_source_spans(spans, pages, [])


def test_workspace_error_identifies_document_field_and_both_attempts(client, database_session):
    from paperpilot.main import app
    from paperpilot.rag_api import get_procurement_engine
    from test_document_intelligence import add_doc
    name = 'fr01_invoice.pdf'
    pages = pages_for(name)
    raw = deepcopy(FIXTURES[name]); raw['supplier']['quote'] = 'Invented quotation'
    spans = as_spans(FIXTURES[name], pages); spans['supplier']['page'] = 99
    engine, calls = fake_engine(raw, spans)
    app.dependency_overrides[get_procurement_engine] = lambda: engine
    document_id = add_doc(database_session, pages[1], name)
    response = client.post(f'/workspace/extract/{document_id}')
    assert response.status_code == 422
    message = response.json()['detail']
    assert name in message and f'Document {document_id}' in message
    assert 'attempt 1: supplier (page 1)' in message and 'attempt 2: supplier' in message
    assert len(calls) == 2
