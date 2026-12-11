import copy
from paperpilot.main import app
from paperpilot.models import OcrPage, OcrResult, OcrStatus
from paperpilot.rag_api import get_procurement_engine
from test_procurement import sample
from test_document_intelligence import add_doc


def prepared(client, db):
    samples={}; ids=[]; calls=[]
    for kind,kwargs in [('invoice',{'qty':12}),('purchase_order',{}),('supplier_agreement',{})]:
        text,data=sample(kind,**kwargs)
        if kind=='supplier_agreement': data['items']=[]
        samples[text]=data; ids.append(add_doc(db,text,kind+'.pdf'))
    class Engine:
        chat_model='test'
        def extract(self,pages):
            calls.append(pages);return samples[pages[1]]
    app.dependency_overrides[get_procurement_engine]=Engine
    snaps=[]
    for i in ids:
        response=client.post(f'/workspace/extract/{i}');assert response.status_code==200,response.text
        snaps.append(response.json())
    return ids,snaps,calls


def audit_request(ids,snaps):
    return {**dict(zip(('invoice_id','order_id','contract_id'),ids)),**dict(zip(('invoice_snapshot_id','order_snapshot_id','contract_snapshot_id'),[s['snapshot_id'] for s in snaps]))}


def test_correction_is_versioned_and_old_report_immutable(client,database_session):
    ids,snaps,calls=prepared(client,database_session)
    request=audit_request(ids,snaps)
    before=client.post('/workspace/audits',json=request).json();aid=before['audit_id']
    original=snaps[0]; sid=original['snapshot_id']
    r=client.post(f'/workspace/extractions/{sid}/corrections',json={'data':original['data'],'note':'Reviewed against OCR.'})
    assert r.status_code==200,r.text
    revised=r.json(); assert revised['parent_snapshot_id']==sid and revised['snapshot_id']!=sid and revised['origin']=='manual_correction'
    assert client.get(f'/workspace/audits/{aid}').json()['extractions'][0]['snapshot_id']==sid
    assert client.post('/workspace/audits',json=request).status_code==422
    assert client.post(f'/workspace/extractions/{sid}/corrections',json={'data':original['data'],'note':'stale'}).status_code==409
    snaps[0]=revised
    assert client.post('/workspace/audits',json=audit_request(ids,snaps)).status_code==200
    assert len(calls)==3
    assert len(client.get(f'/workspace/documents/{ids[0]}/history').json())==2


def test_correction_rejects_wrong_evidence(client,database_session):
    ids,snaps,_=prepared(client,database_session)
    invalid=copy.deepcopy(snaps[0]['data']);invalid['items'][0]['quantity']['value']='999'
    r=client.post(f"/workspace/extractions/{snaps[0]['snapshot_id']}/corrections",json={'data':invalid,'note':'Unsupported correction'})
    assert r.status_code==422
    assert len(client.get(f'/workspace/documents/{ids[0]}/history').json())==1


def test_new_ocr_invalidates_snapshot_but_not_history(client,database_session):
    ids,snaps,_=prepared(client,database_session);old=snaps[0]
    ocr=OcrResult(document_id=ids[0],status=OcrStatus.SUCCEEDED,engine='test',text='New OCR')
    database_session.add(ocr);database_session.flush();database_session.add(OcrPage(ocr_result_id=ocr.id,page_number=1,text='New OCR'));database_session.commit()
    assert ids[0] not in {r['document_id'] for r in client.get('/workspace/extractions').json()}
    assert not client.get(f"/workspace/extractions/{old['snapshot_id']}").json()['current']
    assert client.post('/workspace/audits',json=audit_request(ids,snaps)).status_code==422


def test_cross_document_snapshot_rejected(client,database_session):
    ids,snaps,_=prepared(client,database_session);request=audit_request(ids,snaps);request['invoice_snapshot_id']=snaps[1]['snapshot_id']
    assert client.post('/workspace/audits',json=request).status_code==422


def test_agreement_reference_is_not_invoice_reference(client,database_session):
    from paperpilot.procurement import ProcurementDocument
    from paperpilot.workspace import validate_snapshot_data
    import pytest
    text,data=sample('supplier_agreement');data['items']=[];text+='\nAgreement reference: AGR-1'
    data['invoice_reference']={'value':'AGR-1','page':1,'quote':'Agreement reference: AGR-1'}
    with pytest.raises(ValueError,match='invoice reference'):
        validate_snapshot_data(ProcurementDocument.model_validate(data),{1:text})
