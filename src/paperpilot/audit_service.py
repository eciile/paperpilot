"""Deterministic reconciliation of human-reviewed invoice and order line items."""
from decimal import Decimal
from typing import Annotated
from pydantic import BaseModel, Field, model_validator
from paperpilot.ocr_repository import get_latest_successful_ocr_result
from paperpilot.models import DocumentRecord, OcrPage
from sqlalchemy import select

Money = Annotated[Decimal, Field(ge=0, max_digits=18, decimal_places=4, allow_inf_nan=False)]

class Line(BaseModel):
    sku: str = Field(min_length=1,max_length=100)
    quantity: Money
    unit_price: Money
    evidence: str = Field(min_length=1,max_length=1500)

class ReviewedDocument(BaseModel):
    document_id: int = Field(gt=0)
    currency: str = Field(pattern=r'^[A-Z]{3}$')
    lines: list[Line] = Field(min_length=1,max_length=500)

    @model_validator(mode='after')
    def unique_skus(self):
        keys=[x.sku.strip().casefold() for x in self.lines]
        if any(not x for x in keys) or len(set(keys))!=len(keys):
            raise ValueError('Use unique nonempty SKU identifiers; aggregate repeated SKUs before review.')
        return self

class AuditRequest(BaseModel):
    invoice: ReviewedDocument
    order: ReviewedDocument


def evidence_for(session, doc):
    record=session.get(DocumentRecord,doc.document_id)
    ocr=get_latest_successful_ocr_result(session,doc.document_id)
    if not record or not ocr: raise ValueError('Both documents require successful OCR.')
    pages=list(session.scalars(select(OcrPage).where(OcrPage.ocr_result_id==ocr.id)))
    texts=[(p.page_number,p.text) for p in pages] or [(None,ocr.text or '')]
    result={}
    for line in doc.lines:
        quote=' '.join(line.evidence.split())
        matches=[n for n,t in texts if quote and quote in ' '.join(t.split())]
        if not matches: raise ValueError(f'Evidence not found for SKU {line.sku} in document {doc.document_id}.')
        result[line.sku.strip().casefold()]={'document_id':doc.document_id,'ocr_result_id':ocr.id,'filename':record.filename,'page_number':matches[0] if len(matches)==1 else None,'excerpt':line.evidence}
    return result


def reconcile(session, request):
    a,b=request.invoice,request.order
    if a.document_id==b.document_id: raise ValueError('Select two distinct documents.')
    if a.currency!=b.currency: raise ValueError('Currency mismatch; conversion is not supported.')
    ae,be=evidence_for(session,a),evidence_for(session,b)
    invoice={x.sku.strip().casefold():x for x in a.lines}; order={x.sku.strip().casefold():x for x in b.lines}
    findings=[]
    for key in sorted(invoice.keys()|order.keys()):
        x,y=invoice.get(key),order.get(key)
        sources=[d[key] for d in (ae,be) if key in d]
        def add(kind,actual=None,expected=None):
            findings.append({'sku':key,'kind':kind,'actual':actual,'expected':expected,'sources':sources})
        if x is None: add('order_item_not_in_invoice'); continue
        if y is None: add('invoice_item_not_in_order'); continue
        if x.quantity!=y.quantity: add('quantity_mismatch',str(x.quantity),str(y.quantity))
        if x.unit_price!=y.unit_price: add('unit_price_mismatch',str(x.unit_price),str(y.unit_price))
    return {'status':'review_required' if findings else 'no_line_discrepancies_detected','currency':a.currency,'findings':findings,'invoice_total':str(sum((x.quantity*x.unit_price for x in a.lines),Decimal(0))),'order_total':str(sum((x.quantity*x.unit_price for x in b.lines),Decimal(0))), 'limitations':'Compares user-reviewed line items only; does not verify taxes, document identity, completeness, or whether numeric inputs match evidence. Human approval required.'}
