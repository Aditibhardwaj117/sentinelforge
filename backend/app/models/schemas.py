from pydantic import BaseModel, Field
from typing import Any

class IngestResponse(BaseModel):
    filename: str; document_id: int; duplicate: bool; chunks: int

class QueryRequest(BaseModel):
    question: str = Field(min_length=3, max_length=4000)
    top_k: int = Field(default=5, ge=1, le=10)

class Citation(BaseModel):
    filename: str; locator: str; content: str

class QueryResponse(BaseModel):
    answer: str; citations: list[Citation]; model_mode: str; external_processing: bool

class TaskRequest(BaseModel):
    prompt: str = Field(min_length=5, max_length=4000)
    repository_id: int

class TaskResponse(BaseModel):
    task_id: int; plan: str; evidence: list[dict[str, Any]]; diff: str; risk_notes: str; status: str

class ApprovalRequest(BaseModel):
    approved: bool

class ExecutionResponse(BaseModel):
    task_id: int; status: str; output: str; exit_code: int | None
