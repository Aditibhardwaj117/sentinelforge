from fastapi.testclient import TestClient
from app.main import app
client=TestClient(app)
def test_health(): assert client.get('/api/health').status_code==200
def test_openapi(): assert client.get('/openapi.json').status_code==200
def test_documents(): assert client.get('/api/documents').status_code==200
def test_repositories(): assert client.get('/api/repositories').status_code==200
def test_approval_requires_task(): assert client.post('/api/tasks/999999/approval',json={'approved':True}).status_code==404
def test_execute_requires_task(): assert client.post('/api/tasks/999999/execute').status_code==404
