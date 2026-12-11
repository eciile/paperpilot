"""Add OCR page provenance and local search index."""
from alembic import op
import sqlalchemy as sa

revision = '91f26a0c42ab'
down_revision = 'e23aed4cc1bc'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('ocr_pages',
        sa.Column('ocr_result_id', sa.Integer(), sa.ForeignKey('ocr_results.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('page_number', sa.Integer(), primary_key=True),
        sa.Column('text', sa.Text(), nullable=False))
    op.create_table('search_chunks',
        sa.Column('id', sa.String(160), primary_key=True),
        sa.Column('ocr_result_id', sa.Integer(), sa.ForeignKey('ocr_results.id', ondelete='CASCADE'), nullable=False),
        sa.Column('model', sa.String(100), nullable=False),
        sa.Column('page_number', sa.Integer(), nullable=True),
        sa.Column('text', sa.Text(), nullable=False),
        sa.Column('embedding', sa.JSON(), nullable=False))
    op.create_index('ix_search_chunks_ocr_result_id', 'search_chunks', ['ocr_result_id'])


def downgrade():
    op.drop_table('search_chunks')
    op.drop_table('ocr_pages')
