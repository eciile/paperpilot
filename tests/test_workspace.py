from paperpilot.main import app
from paperpilot.rag_api import get_procurement_engine
from test_procurement import sample
from test_document_intelligence import add_doc


def test_workspace_cache_matching_and_review(client,database_session):
    samples={}; ids=[]; calls=[]
    for kind,kwargs in [('invoice',{'qty':12}),('purchase_order',{}),('supplier_agreement',{})]:
        text,data=sample(kind,**kwargs)
        if kind=='supplier_agreement': data['items']=[]
        samples[text]=data; ids.append(add_doc(database_session,text,kind+'.pdf'))
    class Engine:
        chat_model='test'
        def extract(self,pages):
            calls.append(pages); return samples[pages[1]]
    app.dependency_overrides[get_procurement_engine]=Engine
    for i in ids:
        r=client.post(f'/workspace/extract/{i}'); assert r.status_code==200,r.text
    assert client.post(f'/workspace/extract/{ids[0]}').json()['cached']
    assert len(calls)==3
    match=client.get(f'/workspace/matches/{ids[0]}').json()
    assert match['purchase_order'][0]['document_id']==ids[1]
    r=client.post('/workspace/audits',json=dict(zip(('invoice_id','order_id','contract_id'),ids)))
    assert r.status_code==200,r.text
    data=r.json(); aid=data['audit_id']; assert len(calls)==3
    assert data['findings'][0]['kind']=='quantity_mismatch'
    assert client.get('/workspace/audits').json()[0]['audit_id']==aid
    assert client.post(f'/workspace/audits/{aid}/reviews',json={'decision':'acknowledged','note':'Checked source'}).json()['reviews'][0]['note']=='Checked source'
    assert client.get(f'/workspace/audits/{aid}').json()['status']=='review_required'
    assert client.post(f'/workspace/extract/{ids[0]}?force=true').json()['cached']==False
    assert len(calls)==4
    assert client.get('/audit-ui').status_code==200


def test_missing_audit(client):
    assert client.get('/workspace/audits/999').status_code==404
    assert client.post('/workspace/audits/999/reviews',json={'decision':'acknowledged','note':'checked'}).status_code==404
