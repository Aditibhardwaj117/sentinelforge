from pathlib import Path
from sqlalchemy.orm import Session
from app.models.entities import Repository
from app.services.security import allowed_file, safe_repo_root
from app.core.config import settings

class RepositoryService:
    def __init__(self, db: Session):
        self.db = db

    def register(self, name: str, root: str):
        if not name or len(name) > 255:
            raise ValueError("Repository name is required")
        p = safe_repo_root(Path(settings.workspace_root), root)
        repo = Repository(name=name, root_path=str(p))
        self.db.add(repo)
        self.db.commit()
        self.db.refresh(repo)
        return repo

    def inspect(self, repo_id: int):
        repo = self.db.get(Repository, repo_id)
        if not repo:
            raise ValueError("Repository not found")
        root = Path(repo.root_path).resolve()
        if not root.is_dir():
            raise ValueError("Repository directory is unavailable")
        files = []
        for candidate in root.rglob("*"):
            if candidate.is_symlink():
                continue
            if candidate.is_file() and ".git" not in candidate.parts and allowed_file(candidate):
                rel = candidate.relative_to(root)
                files.append(str(rel))
                if len(files) >= settings.max_files:
                    break
        return {"repository": repo.name, "files": files}
