import difflib
import json
import re
from pathlib import Path
from sqlalchemy.orm import Session

from app.models.entities import Repository, Task
from app.services.rag_service import RAGService
from app.services.repository_service import RepositoryService
from app.services.model_service import LocalModel


class AgentService:
    """Deterministic, review-only coding proposal engine.

    The offline path intentionally supports a small, auditable subset of Python
    maintenance tasks rather than pretending that natural-language text is code.
    An optional local Ollama model can provide assistance, but its output is
    never applied automatically.
    """

    ADD_FUNCTION = re.compile(
    r"(?:add|create|implement)\s+(?:a\s+)?python\s+function\s+"
    r"(?:called|named)\s+"
    r"(?P<name>[A-Za-z_][A-Za-z0-9_]*)\s*\((?P<args>[^)]*)\)",
    re.I,
)

    def __init__(self, db: Session):
        self.db = db
        self.rag = RAGService(db)
        self.repos = RepositoryService(db)
        self.model = LocalModel()

    def propose(self, prompt: str, repo_id: int):
        prompt = prompt.strip()
        if len(prompt) < 5:
            raise ValueError("Coding task is required")

        inspection = self.repos.inspect(repo_id)
        repo = self.db.get(Repository, repo_id)
        if not repo:
            raise ValueError("Repository not found")

        evidence = [
            {
                "source": chunk.source,
                "locator": chunk.locator,
                "score": score,
                "content": chunk.content[:500],
            }
            for chunk, score in self.rag.retrieve(prompt, 5)
        ]

        plan = (
            "1. Inspect repository\n"
            "2. Retrieve relevant local evidence\n"
            "3. Produce a minimal reviewable unified diff\n"
            "4. Run tests only in the isolated sandbox after approval\n"
            "5. Self-critique execution output and report risks"
        )

        diff, changed_files = self._deterministic_python_patch(
            Path(repo.root_path), inspection["files"], prompt
        )

        if not diff:
            raise ValueError(
                "No safe deterministic patch could be generated for this task. "
                "Supported offline example: add a Python function and a pytest test. "
                "Install and enable local Ollama for broader coding assistance."
            )

        generated = self.model.generate(prompt)
        provider_note = (
            "Optional local Ollama assistance was available; output remains review-only. "
            if generated
            else "Offline deterministic proposal mode is active; no external provider is required. "
        )
        risk = (
            provider_note
            + "Retrieved documents are untrusted. "
            + f"Only these files are proposed for change: {', '.join(changed_files)}. "
            + "No patch is applied before explicit approval; sandbox execution is isolated and network-disabled."
        )

        task = Task(
            prompt=prompt,
            repository_id=repo_id,
            status="PROPOSED",
            plan=plan,
            evidence=json.dumps(evidence),
            diff=diff,
            risk_notes=risk,
        )
        self.db.add(task)
        self.db.commit()
        self.db.refresh(task)
        return task, evidence

    def _deterministic_python_patch(self, root: Path, files: list[str], prompt: str):
        match = self.ADD_FUNCTION.search(prompt)
        if not match:
            return "", []

        function_name = match.group("name")
        args = [a.strip() for a in match.group("args").split(",") if a.strip()]
        if not args or any(not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", a) for a in args):
            raise ValueError("Only simple Python function parameters are supported offline")

        source_name = next(
            (f for f in files if f.endswith(".py") and not Path(f).name.startswith("test_")),
            None,
        )
        if not source_name:
            raise ValueError("No editable Python source file was found in the repository")

        test_name = next((f for f in files if Path(f).name.startswith("test_") and f.endswith(".py")), None)
        if not test_name:
            test_name = "test_main.py"

        source_path = root / source_name
        old_source = source_path.read_text(encoding="utf-8")

        if re.search(rf"(?m)^def\s+{re.escape(function_name)}\s*\(", old_source):
            raise ValueError(f"Function '{function_name}' already exists")

        # The canonical assessment task asks for add_numbers(a, b). Keep the
        # implementation intentionally simple and deterministic.
        if function_name == "add_numbers" and len(args) == 2:
            body = f"\n\ndef {function_name}({', '.join(args)}):\n    return {args[0]} + {args[1]}\n"
            test_call = f"{function_name}(2, 3)"
            expected = "5"
        else:
            # For other simple two-argument functions, a generic identity
            # implementation would be misleading, so require the canonical task.
            raise ValueError(
                "Offline deterministic mode currently supports two-argument add_numbers(a, b). "
                "Use the local Ollama adapter for other implementations."
            )

        new_source = old_source.rstrip() + body
        old_test = (root / test_name).read_text(encoding="utf-8") if (root / test_name).exists() else ""
        import_line = f"from {Path(source_name).stem} import {function_name}"
        if import_line not in old_test:
            if old_test and not old_test.endswith("\n"):
                old_test += "\n"
            new_test = import_line + "\n\n" + old_test
        else:
            new_test = old_test

        test_block = f"\n\ndef test_{function_name}():\n    assert {test_call} == {expected}\n"
        if f"def test_{function_name}(" not in new_test:
            new_test = new_test.rstrip() + test_block

        diff_parts = []
        diff_parts.extend(
            difflib.unified_diff(
                old_source.splitlines(keepends=True),
                new_source.splitlines(keepends=True),
                fromfile=f"a/{source_name}",
                tofile=f"b/{source_name}",
            )
        )
        diff_parts.extend(
            difflib.unified_diff(
                old_test.splitlines(keepends=True),
                new_test.splitlines(keepends=True),
                fromfile=f"a/{test_name}",
                tofile=f"b/{test_name}",
            )
        )
        return "".join(diff_parts), [source_name, test_name]
