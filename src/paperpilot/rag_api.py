"""Search, question answering and reconciliation endpoints."""
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from paperpilot.database import get_database_session
from paperpilot.rag_service import LocalOllama, RagError, index_document, search, answer_question
from paperpilot.audit_service import AuditRequest, reconcile

router=APIRouter(tags=['document intelligence'])

def get_rag_engine():
    return LocalOllama()

class SearchRequest(BaseModel):
    question: str = Field(min_length=1,max_length=2000)
    document_ids: list[int] | None = Field(default=None,max_length=100)
    k: int = Field(default=5,ge=1,le=20)
    mode: Literal['dense','lexical','hybrid']='hybrid'

@router.post('/documents/{document_id}/index')
def index(document_id:int, session:Session=Depends(get_database_session), engine=Depends(get_rag_engine)):
    try: return index_document(session,document_id,engine)
    except RagError as e:
        session.rollback(); raise HTTPException(422, str(e)) from e

@router.post('/search')
def retrieve(request:SearchRequest, session:Session=Depends(get_database_session), engine=Depends(get_rag_engine)):
    try: return {'sources':search(session,request.question,engine,request.document_ids,request.k,request.mode)}
    except RagError as e: raise HTTPException(503,str(e)) from e

@router.post('/rag/query')
def ask(request:SearchRequest, session:Session=Depends(get_database_session), engine=Depends(get_rag_engine)):
    try: return answer_question(session,request.question,engine,request.document_ids,request.k,request.mode)
    except RagError as e: raise HTTPException(503,str(e)) from e

@router.post('/audit/reconcile')
def audit(request:AuditRequest, session:Session=Depends(get_database_session)):
    try: return reconcile(session,request)
    except ValueError as e: raise HTTPException(422,str(e)) from e

from paperpilot.procurement import ProcurementOllama, extract_document, audit_documents


def get_procurement_engine():
    return ProcurementOllama()


class ProcurementAuditRequest(BaseModel):
    invoice_id: int = Field(gt=0)
    order_id: int = Field(gt=0)
    contract_id: int | None = Field(default=None, gt=0)


@router.post('/documents/{document_id}/procurement/extract')
def procurement_extract(document_id: int, session: Session = Depends(get_database_session), engine=Depends(get_procurement_engine)):
    try:
        return extract_document(session, document_id, engine)
    except (ValueError, KeyError, TypeError) as e:
        raise HTTPException(422, 'Invalid or insufficient procurement evidence: '+str(e)) from e
    except RagError as e:
        raise HTTPException(503, str(e)) from e


@router.post('/audit/procurement')
def procurement_audit(request: ProcurementAuditRequest, session: Session = Depends(get_database_session), engine=Depends(get_procurement_engine)):
    try:
        records = [extract_document(session, i, engine) for i in (request.invoice_id,request.order_id,request.contract_id) if i is not None]
        return audit_documents(*records)
    except (ValueError, KeyError, TypeError) as e:
        raise HTTPException(422, 'Invalid or insufficient procurement evidence: '+str(e)) from e
    except RagError as e:
        raise HTTPException(503, str(e)) from e
