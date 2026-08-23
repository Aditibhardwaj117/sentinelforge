import pytest
from app.core.db import Base, engine, SessionLocal
from app.services.rag_service import RAGService
from app.models.entities import Document

@pytest.fixture
def db():
    Base.metadata.create_all(engine); s=SessionLocal(); yield s; s.query(Document).delete(); s.commit(); s.close()
def test_ingest_and_retrieve(db):
    d,dup,n=RAGService(db).ingest("x.txt",b"Python functions can be tested with pytest.")
    assert not dup and n==1 and RAGService(db).retrieve("pytest")
def test_duplicate_detection(db):
    RAGService(db).ingest("x.txt",b"same content")
    _,dup,n=RAGService(db).ingest("other.txt",b"same content")
    assert dup and n==0
def test_delete_indexed_content(db):
    d,_,_=RAGService(db).ingest("x.txt",b"delete me")
    RAGService(db).delete(d.id)
    assert db.query(Document).count()==0
