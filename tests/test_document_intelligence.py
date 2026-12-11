import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from paperpilot.models import Base, DocumentRecord, OcrResult, OcrPage, OcrStatus
from paperpilot.rag_service import index_document, search, answer_question, RagError
from paperpilot.audit_service import AuditRequest, reconcile

class FakeEngine:
    model='fake-v1'
    def embed(self,texts):
        return [[1.,0.] if 'payment' in t.lower() else [0.,1.] for t in texts]
    def answer(self,question,sources):
        return {'answer':'30 days','citations':[sources[0]['chunk_id']]}

@pytest.fixture
def db():
    engine=create_engine('sqlite://')
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session
    engine.dispose()

def add_doc(db, text, name='invoice.pdf', page=1):
    doc=DocumentRecord(filename=name,content_type='application/pdf',size_bytes=100,sha256=f'{name:0<64}')
    db.add(doc);db.flush()
    ocr=OcrResult(document_id=doc.id,status=OcrStatus.SUCCEEDED,engine='test',text=text)
    db.add(ocr);db.flush()
    if page is not None:db.add(OcrPage(ocr_result_id=ocr.id,page_number=page,text=text))
    db.commit();return doc.id

def test_index_and_citations(db):
    a=add_doc(db,'Payment within 30 days.',page=2)
    b=add_doc(db,'Supplier ABC','other.pdf')
    e=FakeEngine()
    assert index_document(db,a,e)['chunk_count']==1
    index_document(db,a,e);index_document(db,b,e)
    hits=search(db,'payment',e,k=2)
    assert len(hits)==2 and hits[0]['document_id']==a and hits[0]['page_number']==2
    assert answer_question(db,'payment',e)['sources'][0]['excerpt']=='Payment within 30 days.'
    assert search(db,'payment',e,[b],mode='lexical')==[]

def test_invalid_citation_abstains(db):
    a=add_doc(db,'Payment within 30 days.');e=FakeEngine();index_document(db,a,e)
    e.answer=lambda *args: {'answer':'false','citations':['invented']}
    assert answer_question(db,'payment',e)['status']=='insufficient_evidence'

def test_legacy_provenance_unknown(db):
    a=add_doc(db,'Payment within 30 days.',page=None);e=FakeEngine()
    assert not index_document(db,a,e)['page_provenance']
    assert search(db,'payment',e)[0]['page_number'] is None

def test_new_ocr_invalidates_old_index(db):
    a=add_doc(db,'Payment within 30 days.');e=FakeEngine();index_document(db,a,e)
    db.add(OcrResult(document_id=a,status=OcrStatus.SUCCEEDED,engine='test',text='new text'));db.commit()
    assert search(db,'payment',e)==[]

def test_invalid_embedding(db):
    a=add_doc(db,'Payment within 30 days.');e=FakeEngine();e.embed=lambda texts:[[0.,0.]]
    with pytest.raises(RagError):index_document(db,a,e)

def test_reconciliation(db):
    a=add_doc(db,'SKU A 10 x 124');b=add_doc(db,'SKU A 10 x 100','order.pdf',2)
    req=AuditRequest.model_validate({'invoice':{'document_id':a,'currency':'EUR','lines':[{'sku':'A','quantity':'10','unit_price':'124','evidence':'SKU A 10 x 124'}]},'order':{'document_id':b,'currency':'EUR','lines':[{'sku':'A','quantity':'10','unit_price':'100','evidence':'SKU A 10 x 100'}]}})
    result=reconcile(db,req)
    assert result['status']=='review_required' and result['invoice_total']=='1240'
    assert result['findings'][0]['kind']=='unit_price_mismatch'
    assert result['findings'][0]['sources'][1]['page_number']==2
    req.order.lines[0].evidence='invented'
    with pytest.raises(ValueError):reconcile(db,req)

def test_no_evidence(db):
    assert answer_question(db,'payment',FakeEngine())['status']=='insufficient_evidence'
