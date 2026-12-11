import pytest
from paperpilot.procurement import ProcurementDocument, validate_document, audit_documents, extract_document
from test_document_intelligence import db, add_doc


def fact(value,quote): return {'value':value,'quote':quote,'page':1}

def sample(kind,qty=10,price=100,days=30):
    heading={'invoice':'INVOICE','purchase_order':'PURCHASE ORDER','supplier_agreement':'SUPPLIER AGREEMENT'}[kind]
    text=f'{heading}\nSupplier: ABC\nOrder: PO-1\nCurrency: EUR\nSKU: A\nQuantity: {qty}\nUnit price: {price}\nNet total: {qty*price}\nPayment within {days} days of receipt'
    data={'kind':kind,'kind_evidence':{'page':1,'quote':heading},'supplier':fact('ABC','Supplier: ABC'),'order_reference':fact('PO-1','Order: PO-1'),'invoice_reference':None,'agreement_reference':None,'currency':fact('EUR','Currency: EUR'),'net_total':fact(qty*price,f'Net total: {qty*price}'),'payment_days':fact(days,f'Payment within {days} days'),'payment_basis':fact('of receipt','of receipt'),'payment_method':None,'items':[{'description':None,'evidence':{'page':1,'quote':f'SKU: A\nQuantity: {qty}\nUnit price: {price}'},'sku':fact('A','SKU: A'),'quantity':fact(qty,f'Quantity: {qty}'),'unit_price':fact(price,f'Unit price: {price}')} ]}
    return text,data


def record(kind,id,**kwargs):
    text,data=sample(kind,**kwargs)
    validate_document(ProcurementDocument.model_validate(data),{1:text})
    return {'document_id':id,'ocr_result_id':id,'filename':kind+'.pdf','data':data}


def test_numeric_evidence_rejects_wrong_value():
    text,data=sample('invoice');data['items'][0]['quantity']['value']=12
    with pytest.raises(ValueError):validate_document(ProcurementDocument.model_validate(data),{1:text})


def test_wrong_page_rejected():
    text,data=sample('invoice');data['supplier']['page']=2
    with pytest.raises(ValueError):validate_document(ProcurementDocument.model_validate(data),{1:text})


def test_audit_discrepancies():
    result=audit_documents(record('invoice',1,qty=12,price=124,days=10),record('purchase_order',2),record('supplier_agreement',3,days=15))
    assert {f['kind'] for f in result['findings']}=={'quantity_mismatch','unit_price_mismatch','payment_duration_mismatch'}
    assert result['invoice_total']=='1488' and result['status']=='review_required'
    assert all(len(f['sources'])==2 for f in result['findings'])


def test_clean_case():
    result=audit_documents(record('invoice',1),record('purchase_order',2),record('supplier_agreement',3))
    assert result['findings']==[] and result['unverified']==[]
    assert result['status']=='review_required'


def test_wrong_supplier():
    a=record('invoice',1); b=record('purchase_order',2); b['data']['supplier']['value']='XYZ'
    with pytest.raises(ValueError):audit_documents(a,b)


def test_missing_currency_blocks_line_comparison():
    a=record('invoice',1,qty=12);b=record('purchase_order',2);b['data']['currency']=None
    result=audit_documents(a,b)
    assert not result['findings'] and 'currency_unverified_or_mismatch' in result['unverified']


def test_extract_real_database_fake_model(db):
    text,data=sample('invoice');id=add_doc(db,text)
    class Engine:
        def extract(self,pages):
            assert pages=={1:text};return data
    result=extract_document(db,id,Engine())
    assert result['status']=='unreviewed' and result['data']['items'][0]['quantity']['value']=='10'


def test_contract_missing_reference_does_not_block_invoice_order_check():
    a=record('invoice',1,qty=12);b=record('purchase_order',2);c=record('supplier_agreement',3,days=15)
    c['data']['order_reference']=None
    result=audit_documents(a,b,c)
    assert result['line_comparison_performed']
    assert {f['kind'] for f in result['findings']}=={'quantity_mismatch'}
    assert result['payment_duration_comparison'] is None


def test_matching_payment_duration_not_same_due_date():
    a=record('invoice',1);b=record('purchase_order',2);c=record('supplier_agreement',3)
    a['data']['payment_basis']=None
    result=audit_documents(a,b,c)
    assert result['payment_duration_comparison']['same_duration']
    assert 'payment_start_event_unverified_or_different' in result['unverified']


def test_item_block_must_include_field_quotes():
    text,data=sample('invoice');data['items'][0]['evidence']['quote']='SKU: A'
    with pytest.raises(ValueError):validate_document(ProcurementDocument.model_validate(data),{1:text})


def test_procurement_endpoint(client,database_session):
    from paperpilot.main import app
    from paperpilot.rag_api import get_procurement_engine
    samples={}
    ids=[]
    for kind,kwargs in [('invoice',{'qty':12}),('purchase_order',{}),('supplier_agreement',{})]:
        text,data=sample(kind,**kwargs);samples[text]=data
        ids.append(add_doc(database_session,text,kind+'.pdf'))
    class Engine:
        def extract(self,pages):return samples[pages[1]]
    app.dependency_overrides[get_procurement_engine]=Engine
    response=client.post('/audit/procurement',json=dict(zip(('invoice_id','order_id','contract_id'),ids)))
    assert response.status_code==200,response.text
    result=response.json()
    assert result['findings'][0]['kind']=='quantity_mismatch'
    assert result['payment_duration_comparison']['same_duration']
    assert client.post('/documents/9999/procurement/extract').status_code==422
