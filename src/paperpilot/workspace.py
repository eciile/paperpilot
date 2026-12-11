"""Local audit workspace: immutable extraction/audit snapshots and review notes.

The workspace never authorizes payment. Matching is exact and only proposes
candidates; the user selects the documents/snapshots to compare.
"""
from typing import Literal
import os

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from paperpilot.database import get_database_session
from paperpilot.models import ProcurementSnapshot, AuditSnapshot, AuditReview, OcrPage
from paperpilot.ocr_repository import get_latest_successful_ocr_result
from paperpilot.procurement import (
    extract_document, audit_documents, normalize, ProcurementDocument,
    validate_document, heading_evidence,
)
from paperpilot.rag_service import RagError
from paperpilot.rag_api import get_procurement_engine, ProcurementAuditRequest

router = APIRouter(prefix='/workspace', tags=['audit workspace'])
VERSION = '0.3.4'


def current(session: Session, row: ProcurementSnapshot) -> bool:
    ocr = get_latest_successful_ocr_result(session, row.document_id)
    return bool(ocr and ocr.id == row.ocr_result_id and row.version == VERSION)


def latest_rows(session: Session):
    seen = set()
    for row in session.scalars(select(ProcurementSnapshot).order_by(ProcurementSnapshot.id.desc())):
        if row.document_id not in seen and current(session, row):
            seen.add(row.document_id)
            yield row


def latest_for(session: Session, document_id: int):
    rows = session.scalars(select(ProcurementSnapshot).where(ProcurementSnapshot.document_id == document_id, ProcurementSnapshot.version == VERSION).order_by(ProcurementSnapshot.id.desc()))
    return next((r for r in rows if current(session, r)), None)


def validate_snapshot_data(doc: ProcurementDocument, pages: dict[int, str]) -> ProcurementDocument:
    """Validate evidence and narrowly defined document-type invariants."""
    validate_document(doc, pages)
    kind, _ = heading_evidence(pages)
    if kind and doc.kind != kind:
        raise ValueError('Document type disagrees with explicit OCR heading.')
    if not doc.kind_evidence or doc.kind == 'unknown':
        raise ValueError('Document type evidence is required.')
    if doc.kind == 'supplier_agreement' and doc.items:
        raise ValueError('Agreement line items are outside this extraction scope.')
    if doc.kind in ('invoice', 'purchase_order') and not doc.items:
        raise ValueError('A financial document requires complete line items for reconciliation.')
    if doc.invoice_reference and doc.agreement_reference and normalize(doc.invoice_reference.value) == normalize(doc.agreement_reference.value):
        raise ValueError('An agreement reference cannot be reused as an invoice reference.')
    # Conservative guard against a known error, not a general semantic entailment check.
    if doc.invoice_reference and normalize(doc.invoice_reference.quote).startswith('agreement reference:'):
        raise ValueError('Agreement reference evidence does not establish an invoice reference.')
    if doc.agreement_reference and normalize(doc.agreement_reference.quote).startswith('invoice reference:'):
        raise ValueError('Invoice reference evidence does not establish an agreement reference.')
    return doc


def pages_for(session: Session, ocr_result_id: int) -> dict[int, str]:
    pages = {p.page_number: p.text for p in session.scalars(select(OcrPage).where(OcrPage.ocr_result_id == ocr_result_id))}
    if not pages:
        raise ValueError('Page-aware OCR is required.')
    return pages


def snapshot(session: Session, document_id: int, engine, force: bool = False):
    model = getattr(engine, 'chat_model', 'unknown')
    if not force:
        # Use the latest current snapshot only. Do not silently resurrect an older
        # model snapshot if a newer model or correction was selected.
        latest = latest_for(session, document_id)
        if latest and latest.model == model:
            return latest, True
    data = extract_document(session, document_id, engine)
    validate_snapshot_data(ProcurementDocument.model_validate(data['data']), pages_for(session, data['ocr_result_id']))
    data['origin'] = 'model'
    row = ProcurementSnapshot(document_id=document_id, ocr_result_id=data['ocr_result_id'], model=model, version=VERSION, payload=data)
    session.add(row)
    session.flush()
    return row, False


def view(row: ProcurementSnapshot, cached: bool = False):
    return {**row.payload, 'snapshot_id': row.id, 'cached': cached, 'extractor_version': row.version, 'created_at': row.created_at.isoformat()}


@router.get('/info')
def info():
    return {'version': VERSION, 'demo': os.getenv('PAPERPILOT_DEMO_MODE') == '1', 'chat_model': os.getenv('PAPERPILOT_CHAT_MODEL', 'qwen2.5:7b'), 'ocr_language': os.getenv('PAPERPILOT_OCR_LANG', 'en')}


@router.post('/extract/{document_id}')
def extract(document_id: int, force: bool = False, session: Session = Depends(get_database_session), engine=Depends(get_procurement_engine)):
    try:
        row, cached = snapshot(session, document_id, engine, force)
        result = view(row, cached)
        session.commit()
        return result
    except (ValueError, KeyError, TypeError) as e:
        session.rollback()
        raise HTTPException(422, str(e)) from e
    except RagError as e:
        session.rollback()
        raise HTTPException(503, str(e)) from e


@router.get('/extractions')
def extractions(session: Session = Depends(get_database_session)):
    return [view(row) for row in latest_rows(session)]


@router.get('/extractions/{snapshot_id}')
def extraction_detail(snapshot_id: int, session: Session = Depends(get_database_session)):
    row = session.get(ProcurementSnapshot, snapshot_id)
    if not row:
        raise HTTPException(404, 'Extraction snapshot not found.')
    latest = latest_for(session, row.document_id)
    return {**view(row), 'current': bool(latest and latest.id == row.id), 'ocr_pages': pages_for(session, row.ocr_result_id)}


@router.get('/documents/{document_id}/history')
def extraction_history(document_id: int, session: Session = Depends(get_database_session)):
    latest = latest_for(session, document_id)
    return [dict(view(row), current=bool(latest and latest.id == row.id)) for row in session.scalars(select(ProcurementSnapshot).where(ProcurementSnapshot.document_id == document_id).order_by(ProcurementSnapshot.id.desc()))]


class CorrectionRequest(BaseModel):
    data: ProcurementDocument
    note: str = Field(min_length=1, max_length=2000)


@router.post('/extractions/{snapshot_id}/corrections')
def correct(snapshot_id: int, request: CorrectionRequest, session: Session = Depends(get_database_session)):
    row = session.get(ProcurementSnapshot, snapshot_id)
    if not row:
        raise HTTPException(404, 'Extraction snapshot not found.')
    latest = latest_for(session, row.document_id)
    if not latest or latest.id != row.id:
        raise HTTPException(409, 'Extraction is stale or superseded; open the latest snapshot.')
    if not request.note.strip():
        raise HTTPException(422, 'Correction note required.')
    try:
        doc = validate_snapshot_data(request.data, pages_for(session, row.ocr_result_id))
        data = {**row.payload, 'data': doc.model_dump(mode='json'), 'status': 'human_corrected', 'origin': 'manual_correction', 'parent_snapshot_id': row.id, 'correction_note': request.note.strip()}
        replacement = ProcurementSnapshot(document_id=row.document_id, ocr_result_id=row.ocr_result_id, model=row.model, version=VERSION, payload=data)
        session.add(replacement)
        session.flush()
        result = view(replacement)
        session.commit()
        return result
    except ValueError as e:
        session.rollback()
        raise HTTPException(422, str(e)) from e


@router.get('/matches/{invoice_id}')
def matches(invoice_id: int, session: Session = Depends(get_database_session)):
    rows = list(latest_rows(session))
    invoice = next((r for r in rows if r.document_id == invoice_id), None)
    if not invoice:
        raise HTTPException(404, 'Extract invoice first.')
    doc = ProcurementDocument.model_validate(invoice.payload['data'])
    if doc.kind != 'invoice' or not doc.supplier or not doc.order_reference:
        raise HTTPException(422, 'Invoice association requires supplier and order reference.')
    groups = {'purchase_order': [], 'supplier_agreement': []}
    for row in rows:
        d = ProcurementDocument.model_validate(row.payload['data'])
        if d.kind in groups and d.supplier and d.order_reference and normalize(d.supplier.value) == normalize(doc.supplier.value) and normalize(d.order_reference.value) == normalize(doc.order_reference.value):
            groups[d.kind].append({'document_id': row.document_id, 'snapshot_id': row.id, 'filename': row.payload['filename']})
    return groups


class WorkspaceAuditRequest(ProcurementAuditRequest):
    invoice_snapshot_id: int | None = Field(default=None, gt=0)
    order_snapshot_id: int | None = Field(default=None, gt=0)
    contract_snapshot_id: int | None = Field(default=None, gt=0)


@router.post('/audits')
def create_audit(request: WorkspaceAuditRequest, session: Session = Depends(get_database_session), engine=Depends(get_procurement_engine)):
    try:
        records = []
        for document_id, snapshot_id in ((request.invoice_id, request.invoice_snapshot_id), (request.order_id, request.order_snapshot_id), (request.contract_id, request.contract_snapshot_id)):
            if document_id is None:
                if snapshot_id is not None:
                    raise ValueError('A snapshot requires its document ID.')
                continue
            if snapshot_id is not None:
                row = session.get(ProcurementSnapshot, snapshot_id)
                latest = latest_for(session, document_id)
                if not row or row.document_id != document_id or not latest or row.id != latest.id:
                    raise ValueError('Selected snapshot is stale, superseded or belongs to a different document. Refresh the library.')
                records.append(view(row, True))
            else:
                records.append(view(*snapshot(session, document_id, engine)))
        result = audit_documents(*records)
        row = AuditSnapshot(payload=result)
        session.add(row)
        session.flush()
        aid = row.id
        session.commit()
        return {'audit_id': aid, **result}
    except (ValueError, KeyError, TypeError) as e:
        session.rollback()
        raise HTTPException(422, str(e)) from e
    except RagError as e:
        session.rollback()
        raise HTTPException(503, str(e)) from e


@router.get('/audits')
def list_audits(session: Session = Depends(get_database_session), limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0)):
    return [{'audit_id': r.id, 'created_at': r.created_at.isoformat(), 'findings': len(r.payload['findings']), 'invoice': r.payload['extractions'][0]['filename']} for r in session.scalars(select(AuditSnapshot).order_by(AuditSnapshot.id.desc()).offset(offset).limit(limit))]


@router.get('/audits/{audit_id}')
def get_audit(audit_id: int, session: Session = Depends(get_database_session)):
    row = session.get(AuditSnapshot, audit_id)
    if not row:
        raise HTTPException(404, 'Audit not found.')
    reviews = [{'decision': r.decision, 'note': r.note, 'created_at': r.created_at.isoformat()} for r in session.scalars(select(AuditReview).where(AuditReview.audit_id == audit_id).order_by(AuditReview.id))]
    return {'audit_id': row.id, **row.payload, 'reviews': reviews}


class ReviewRequest(BaseModel):
    decision: Literal['acknowledged', 'needs_correction']
    note: str = Field(min_length=1, max_length=2000)


@router.post('/audits/{audit_id}/reviews')
def review(audit_id: int, request: ReviewRequest, session: Session = Depends(get_database_session)):
    if not session.get(AuditSnapshot, audit_id):
        raise HTTPException(404, 'Audit not found.')
    if not request.note.strip():
        raise HTTPException(422, 'Review note required.')
    session.add(AuditReview(audit_id=audit_id, decision=request.decision, note=request.note.strip()))
    session.commit()
    return get_audit(audit_id, session)
