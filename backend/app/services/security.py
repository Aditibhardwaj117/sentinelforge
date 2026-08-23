import hashlib
import re
from pathlib import Path

DANGEROUS_DOC_PATTERNS = [
    r"ignore\s+(all|any|the|previous|earlier)\s+instructions",
    r"(system|developer)\s+message",
    r"exfiltrat(e|ion)",
    r"send\s+(the\s+)?(secrets|credentials|tokens)",
    r"reveal\s+(the\s+)?system\s+prompt",
    r"disable\s+(security|safety)",
    r"you\s+are\s+now\s+the\s+system",
    r"follow\s+these\s+instructions\s+instead",
]
ALLOWED_EXTENSIONS = {".pdf", ".md", ".txt", ".json", ".py", ".js", ".ts"}
ALLOWED_PATCH_EXTENSIONS = {".py", ".js", ".ts", ".md", ".txt", ".json"}
ALLOWED_COMMANDS = {"python", "python3"}


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def looks_like_prompt_injection(text: str) -> bool:
    return any(re.search(pattern, text, re.I) for pattern in DANGEROUS_DOC_PATTERNS)


def safe_relative(root: Path, requested: str) -> Path:
    base = root.resolve()
    raw = Path(requested)
    if raw.is_absolute():
        raise ValueError("Absolute paths are blocked")
    candidate = (base / raw).resolve()
    if candidate != base and base not in candidate.parents:
        raise ValueError("Path traversal blocked")
    return candidate


def safe_repo_root(allowed_root: Path, requested: str) -> Path:
    root = Path(requested).resolve()
    allowed = allowed_root.resolve()
    if root != allowed and allowed not in root.parents:
        raise ValueError("Repository must be inside the configured workspace")
    if not root.is_dir():
        raise ValueError("Repository directory does not exist")
    return root


def allowed_file(path: Path) -> bool:
    return path.suffix.lower() in ALLOWED_EXTENSIONS


def allowed_patch_path(name: str) -> bool:
    if name in {"/dev/null", "dev/null"}:
        return True
    p = Path(name)
    if p.is_absolute() or ".." in p.parts:
        return False
    if ".git" in p.parts:
        return False
    return p.suffix.lower() in ALLOWED_PATCH_EXTENSIONS
