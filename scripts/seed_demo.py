"""Seed isolated, explicitly labelled offline demo fixtures; never use live data."""
import hashlib
import json
import os
from pathlib import Path

from sqlalchemy import select
from paperpilot.database import SessionLocal, DATABASE_URL
from paperpilot.document_service import register_document
from paperpilot.document_storage import get_storage_root
from paperpilot.models import DocumentRecord, OcrResult, OcrPage, OcrStatus, ProcurementSnapshot, AuditSnapshot, utc_now
from paperpilot.procurement import ProcurementDocument, audit_documents
from paperpilot.workspace import VERSION, validate_snapshot_data, view

ROOT = Path(__file__).resolve().parents[1]
DEMO_ROOT = ROOT / '.demo' / f'v{VERSION}'
EXPECTED_URL = 'sqlite:///' + str(DEMO_ROOT / 'paperpilot.db')


def main():
    # Refuse to seed an arbitrary configured database.
    if os.getenv('PAPERPILOT_DEMO_MODE') != '1' or DATABASE_URL != EXPECTED_URL or get_storage_root().resolve() != (DEMO_ROOT/'documents').resolve():
        raise SystemExit('Use scripts/run-demo.sh to seed the isolated demo.')
    fixtures = json.loads((ROOT/'benchmark/demo_fixture.json').read_text())['documents']
    cases = json.loads((ROOT/'benchmark/cases.json').read_text())
    with SessionLocal() as session:
        if session.scalar(select(DocumentRecord.id).limit(1)) is not None:
            if session.scalar(select(AuditSnapshot.id).limit(1)) is None:
                raise SystemExit('Incomplete demo seed. Stop the demo and rename the .demo folder, then retry.')
            print('Existing demo retained, including review notes.')
            return
        snapshots = {}
        for f in fixtures:
            raw = (ROOT/'benchmark/documents'/f['filename']).read_bytes()
            doc = register_document(session, filename=f['filename'], content_type='application/pdf', content=raw, fingerprint=hashlib.sha256(raw).hexdigest(), storage_root=get_storage_root())
            pages = {int(n):text for n,text in f['pages'].items()}
            data = validate_snapshot_data(ProcurementDocument.model_validate(f['data']), pages)
            ocr = OcrResult(document_id=doc.id,status=OcrStatus.SUCCEEDED,engine='demo-captured-ocr',text='\n'.join(pages.values()),completed_at=utc_now())
            session.add(ocr); session.flush()
            session.add_all(OcrPage(ocr_result_id=ocr.id,page_number=n,text=t) for n,t in pages.items())
            payload={'document_id':doc.id,'ocr_result_id':ocr.id,'filename':doc.filename,'schema_version':'1.0','model':'curated-demo-fixture','data':data.model_dump(mode='json'),'status':'unreviewed','origin':'demo_fixture','attempts':0,'validation_errors':[]}
            row=ProcurementSnapshot(document_id=doc.id,ocr_result_id=ocr.id,model=payload['model'],version=VERSION,payload=payload)
            session.add(row); session.flush(); snapshots[f['filename']]=view(row)
        for case in cases:
            result=audit_documents(*(snapshots[case[k]] for k in ('invoice','order','contract')))
            session.add(AuditSnapshot(payload=result))
        session.commit()
    print('Seeded 18 fictional documents and six deterministic audit previews. No model called.')


if __name__ == '__main__':
    main()
