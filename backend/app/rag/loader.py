import json
from pathlib import Path

def extract_text(filename: str, data: bytes) -> str:
    ext = Path(filename).suffix.lower()
    if ext == ".json":
        try:
            return json.dumps(json.loads(data.decode("utf-8", errors="replace")), indent=2)
        except json.JSONDecodeError as exc:
            raise ValueError("Invalid JSON document") from exc
    if ext == ".pdf":
        try:
            from pypdf import PdfReader
            import io
            reader = PdfReader(io.BytesIO(data))
            pages = []
            for number, page in enumerate(reader.pages, start=1):
                pages.append(f"[PAGE {number}]\n{page.extract_text() or ''}")
            return "\n".join(pages)
        except Exception as exc:
            raise ValueError("PDF parsing failed") from exc
    return data.decode("utf-8", errors="replace")

def chunk_text(text: str, size: int = 40, overlap: int = 5):
    """Yield line ranges, keeping citations meaningful instead of character offsets."""
    lines = text.replace("\r\n", "\n").splitlines()
    if not lines:
        return
    start = 0
    while start < len(lines):
        end = min(len(lines), start + size)
        content = "\n".join(lines[start:end])
        if content.strip():
            yield (start + 1, end, content)
        if end == len(lines):
            break
        start = max(start + 1, end - overlap)
