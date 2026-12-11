"""Persist procurement snapshots and append-only audit reviews."""
from alembic import op
import sqlalchemy as sa
revision = 'ab20c301cdef'
down_revision = '91f26a0c42ab'
branch_labels = None
depends_on = None

def upgrade():
    op.create_table('procurement_snapshots',
        sa.Column('id',sa.Integer(),primary_key=True),
        sa.Column('document_id',sa.Integer(),sa.ForeignKey('documents.id'),nullable=False),
        sa.Column('ocr_result_id',sa.Integer(),sa.ForeignKey('ocr_results.id'),nullable=False),
        sa.Column('model',sa.String(200),nullable=False),sa.Column('version',sa.String(30),nullable=False),
        sa.Column('payload',sa.JSON(),nullable=False),sa.Column('created_at',sa.DateTime(timezone=True),nullable=False))
    op.create_index('ix_procurement_snapshots_document_id','procurement_snapshots',['document_id'])
    op.create_table('audit_snapshots',sa.Column('id',sa.Integer(),primary_key=True),sa.Column('payload',sa.JSON(),nullable=False),sa.Column('created_at',sa.DateTime(timezone=True),nullable=False))
    op.create_table('audit_reviews',sa.Column('id',sa.Integer(),primary_key=True),sa.Column('audit_id',sa.Integer(),sa.ForeignKey('audit_snapshots.id'),nullable=False),sa.Column('decision',sa.String(30),nullable=False),sa.Column('note',sa.Text(),nullable=False),sa.Column('created_at',sa.DateTime(timezone=True),nullable=False))
    op.create_index('ix_audit_reviews_audit_id','audit_reviews',['audit_id'])

def downgrade():
    op.drop_table('audit_reviews'); op.drop_table('audit_snapshots'); op.drop_table('procurement_snapshots')
