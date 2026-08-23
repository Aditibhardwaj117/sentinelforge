# SentinelForge

Privacy-first AI developer platform for the Dexter Platform assessment.

## Components
- FastAPI API and OpenAPI surface
- Official MCP Python SDK integration with 5 tools, 1 resource, and 1 prompt
- Local TF-IDF vector retrieval with hashing, deduplication, incremental indexing and citations
- Review-only coding agent workflow
- Python sandbox test execution with explicit approval gate
- React/Vite web application
- SQLite persistence and Docker configuration

## Local run
```bash
python -m venv .venv
# Windows: .venv\\Scripts\\activate
# Linux/macOS: source .venv/bin/activate
pip install -r backend/requirements.txt
uvicorn app.main:app --app-dir backend --reload
```
In another terminal:
```bash
cd frontend
npm install
npm run dev
```
Open http://localhost:5173 and http://localhost:8000/docs.

## Automated checks
`pytest -q backend/tests`

The default mode is fully local/offline retrieval with no external API key. An optional Ollama adapter is included for local code-generation assistance; enable it with `OLLAMA_ENABLED=true` after installing an open-source local model. If Ollama is unavailable, the deterministic review-only proposal path remains functional.

### End-to-end test flow
1. Start the API; bootstrap creates a safe sample repository under `data/workspaces/sample-repo`.
2. Upload a PDF/Markdown/text/JSON/Python/JavaScript/TypeScript document.
3. Ask a question and verify filename + line citations.
4. Select `sample-repo`, submit a coding task, inspect the unified diff and risk notes.
5. Reject the task and verify execution is blocked; then approve it.
6. Execute: the original repository is copied, the approved diff is applied only to the copy, and tests run in Docker with no network, dropped capabilities, memory/CPU/PID/time/output limits.
7. Review `/api/audit` and `/docs`.

The deployed demo must still be tested in an incognito browser, and the assessment's public repository/video/final-SHA submission requirements must be completed separately.

## Sandbox prerequisite
The backend never executes generated code directly on the host. For local sandbox testing, Docker must be installed and the sandbox image must be built once:
```bash
docker build -t sentinelforge-sandbox:latest -f sandbox/Dockerfile .
```
Then start the backend normally. The executor copies the repository to a disposable directory, validates the reviewed diff, applies it to that copy, and runs pytest in the sandbox image with no network, dropped Linux capabilities, read-only root filesystem, memory/CPU/PID/time/output limits. The original repository is never modified by execution.

The Docker Compose file builds the sandbox image for reproducible local setup. The API container does not mount the host Docker socket by default; if the API itself is containerized, sandbox execution requires an explicitly provisioned container-runtime integration. Do not expose a privileged Docker socket to an untrusted public API.
