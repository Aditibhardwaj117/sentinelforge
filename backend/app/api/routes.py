import base64, json, time
from pathlib import Path
from collections import defaultdict, deque
from fastapi import APIRouter, Depends, File, UploadFile, HTTPException, Request
from sqlalchemy.orm import Session
from app.core.db import get_db
from app.core.config import settings
from app.models.entities import Document, Repository, Task, AuditEvent
from app.models.schemas import *
from app.services.rag_service import RAGService
from app.services.repository_service import RepositoryService
from app.services.security import ALLOWED_EXTENSIONS
from app.services.agent_service import AgentService
from app.sandbox.executor import SandboxExecutor
from app.mcp.server import ingest_content, retrieve_context, propose_patch, execute_sandbox

router = APIRouter(prefix="/api")
_rate = defaultdict(deque)

def audit(db, event, detail):
    db.add(AuditEvent(event_type=event, detail=json.dumps(detail)))
    db.commit()

def enforce_rate_limit(request: Request):
    now = time.monotonic()
    bucket = _rate[request.client.host if request.client else "unknown"]
    while bucket and now - bucket[0] > 60:
        bucket.popleft()
    if len(bucket) >= settings.rate_limit_per_minute:
        raise HTTPException(429, "Rate limit exceeded")
    bucket.append(now)

@router.get("/health")
def health():
    return {
        "status": "ok", "model_mode": settings.model_mode,
        "external_processing": settings.external_processing,
        "sandbox": "docker-required",
    }

@router.get("/documents")
def documents(db: Session = Depends(get_db)):
    return [{"id": d.id, "filename": d.filename, "size": d.size, "indexed": d.indexed} for d in db.query(Document).order_by(Document.id.desc()).all()]

@router.post("/ingest", response_model=IngestResponse)
async def ingest(request: Request, file: UploadFile = File(...), db: Session = Depends(get_db)):
    enforce_rate_limit(request)
    if not file.filename:
        raise HTTPException(400, "Filename required")
    filename = file.filename.replace("\\", "/").split("/")[-1]
    if not filename or filename.startswith("."):
        raise HTTPException(400, "Unsafe filename")
    if Path(filename).suffix.lower() not in ALLOWED_EXTENSIONS:
        raise HTTPException(415, "Unsupported file type")
    data = await file.read()
    if len(data) > settings.max_upload_bytes:
        raise HTTPException(413, "File too large")
    try:
        result = ingest_content(filename, base64.b64encode(data).decode(), True)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    audit(db, "ingest", {"filename": filename, "duplicate": result["duplicate"]})
    return IngestResponse(filename=filename, document_id=result["document_id"], duplicate=result["duplicate"], chunks=result["chunks"])

@router.delete("/documents/{document_id}")
def delete_document(document_id: int, db: Session = Depends(get_db)):
    try:
        RAGService(db).delete(document_id)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc
    audit(db, "delete_document", {"document_id": document_id})
    return {"deleted": True}

@router.post("/query", response_model=QueryResponse)
def query(req: QueryRequest, db: Session = Depends(get_db)):
    rows = retrieve_context(req.question, req.top_k)["results"]
    citations = [Citation(filename=x["filename"], locator=x["locator"], content=x["content"][:800]) for x in rows]
    answer = (
        "No relevant local evidence was found. I will not invent an answer."
        if not citations else
        "Based only on local retrieved evidence: " + " ".join(c.content[:240] for c in citations[:3])
    )
    return QueryResponse(answer=answer, citations=citations, model_mode=settings.model_mode, external_processing=settings.external_processing)

@router.get("/repositories")
def repos(db: Session = Depends(get_db)):
    return [{"id": r.id, "name": r.name} for r in db.query(Repository).all()]

@router.post("/repositories")
def register_repo(payload: dict, db: Session = Depends(get_db)):
    try:
        r = RepositoryService(db).register(payload["name"], payload["root_path"])
        return {"id": r.id, "name": r.name}
    except (KeyError, ValueError) as exc:
        raise HTTPException(400, str(exc)) from exc

@router.get("/repositories/{repository_id}")
def inspect_repo(repository_id: int, db: Session = Depends(get_db)):
    try:
        return RepositoryService(db).inspect(repository_id)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc

@router.post("/tasks", response_model=TaskResponse)
def task(req: TaskRequest, db: Session = Depends(get_db)):
    try:
        result = propose_patch(req.prompt, req.repository_id)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    audit(db, "patch_proposed", {"task_id": result["task_id"]})
    return TaskResponse(
        task_id=result["task_id"],
        plan=result["plan"],
        evidence=result["evidence"],
        diff=result["diff"],
        risk_notes=result["risk_notes"],
        status="PROPOSED",
    )


@router.get("/tasks/{task_id}")
def get_task(task_id: int, db: Session = Depends(get_db)):
    t = db.get(Task, task_id)
    if not t:
        raise HTTPException(404, "Task not found")
    return {"task_id": t.id, "status": t.status, "plan": t.plan, "evidence": json.loads(t.evidence), "diff": t.diff, "test_output": t.test_output, "risk_notes": t.risk_notes, "approved": t.approved}

@router.post("/tasks/{task_id}/approval")
def approval(task_id: int, req: ApprovalRequest, db: Session = Depends(get_db)):
    t = db.get(Task, task_id)
    if not t:
        raise HTTPException(404, "Task not found")
    t.approved = req.approved
    t.status = "APPROVED" if req.approved else "REJECTED"
    db.commit()
    audit(db, "approval", {"task_id": task_id, "approved": req.approved})
    return {"task_id": task_id, "status": t.status}

@router.post("/tasks/{task_id}/execute")
def execute(task_id: int, db: Session = Depends(get_db)):
    t = db.get(Task, task_id)
    if not t:
        raise HTTPException(404, "Task not found")
    if not t.approved:
        raise HTTPException(403, "Explicit approval required before sandbox execution")
    try:
        result = execute_sandbox(task_id, approved=True)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    t.test_output = result.get("output", "")
    t.status = "EXECUTED" if result.get("exit_code") == 0 else "FAILED"
    db.commit()
    audit(db, "sandbox_execution", {"task_id": task_id, "exit_code": result.get("exit_code")})
    return ExecutionResponse(
        task_id=task_id,
        status=t.status,
        output=t.test_output,
        exit_code=result.get("exit_code"),
    )


@router.get("/audit")
def audit_log(db: Session = Depends(get_db)):
    return [{"id": a.id, "event_type": a.event_type, "detail": a.detail, "created_at": a.created_at} for a in db.query(AuditEvent).order_by(AuditEvent.id.desc()).limit(100).all()]
