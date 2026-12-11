"""Regression fixtures for the observed French contract reference failure."""
from copy import deepcopy
import pytest
from paperpilot.procurement import ground_french_agreement_reference
from test_french_support import FIXTURES, pages_for, fake_engine
from test_french_evidence import as_spans

@pytest.mark.parametrize('name', [f'fr{i:02d}_contract.pdf' for i in range(1,5)])
def test_reference_from_actual_second_page(name):
    pages = pages_for(name)
    raw = deepcopy(FIXTURES[name])
    raw['agreement_reference'] = {'value':'INVENTED', 'page':1, 'quote':'Invented label'}
    engine, calls = fake_engine(raw)
    doc = engine.extract(pages)
    assert doc.agreement_reference.model_dump() == FIXTURES[name]['agreement_reference']
    assert len(calls) == 1
    assert any('extracted explicit identifier directly' in x for x in engine.last_normalizations)

@pytest.mark.parametrize('name', [f'fr{i:02d}_contract.pdf' for i in range(1,5)])
def test_reference_in_span_retry(name):
    pages = pages_for(name)
    raw = deepcopy(FIXTURES[name])
    raw['supplier']['quote'] = 'Invented supplier quotation'
    spans = as_spans(FIXTURES[name], pages)
    spans['agreement_reference'] = {'value':'WRONG', 'page':1, 'line_start':3, 'line_end':3}
    engine, calls = fake_engine(raw, spans)
    assert engine.extract(pages).agreement_reference.model_dump() == FIXTURES[name]['agreement_reference']
    assert len(calls) == 2

def test_missing_reference_recovered():
    name = 'fr01_contract.pdf'; pages = pages_for(name)
    raw = deepcopy(FIXTURES[name]); raw['agreement_reference'] = None
    assert ground_french_agreement_reference(raw, pages, [])['agreement_reference'] == FIXTURES[name]['agreement_reference']

def test_conflicting_references_rejected():
    name = 'fr01_contract.pdf'; pages = pages_for(name)
    pages[1] += '\nRéférence du contrat : OTHER-42'
    with pytest.raises(ValueError, match='conflicting explicitly labelled'):
        ground_french_agreement_reference(FIXTURES[name], pages, [])

def test_no_label_no_invention():
    name = 'fr01_contract.pdf'; pages = pages_for(name)
    pages[2] = pages[2].replace('Référence du contrat : CTR-F901', 'Objet : CTR-F901')
    raw = deepcopy(FIXTURES[name]); raw['agreement_reference'] = None
    assert ground_french_agreement_reference(raw, pages, []) == raw

def test_invoice_not_rewritten():
    name = 'fr01_invoice.pdf'; pages = pages_for(name)
    pages[1] += '\nRéférence du contrat : OTHER-42'
    assert ground_french_agreement_reference(FIXTURES[name], pages, []) == FIXTURES[name]
