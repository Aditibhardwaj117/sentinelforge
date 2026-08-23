import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.core.db import Base, engine, SessionLocal
from app.services.rag_service import RAGService

def main():
    Base.metadata.create_all(engine)
    db = SessionLocal()
    rag = RAGService(db)
    repo = Path("data/sample_repo")
    for path in sorted(repo.iterdir()):
        if path.is_file():
            rag.ingest(path.name, path.read_bytes())
    cases = json.loads(Path("eval/retrieval.json").read_text(encoding="utf-8"))
    hits = 0
    for case in cases:
        rows = rag.retrieve(case["question"], 3)
        ok = any(row[0].source == case["expected_source"] for row in rows)
        hits += int(ok)
        print(("PASS" if ok else "FAIL"), case["question"])
    print(f"{hits}/{len(cases)} retrieval cases passed")
    db.close()
    return hits == len(cases)

if __name__ == "__main__":
    raise SystemExit(0 if main() else 1)
