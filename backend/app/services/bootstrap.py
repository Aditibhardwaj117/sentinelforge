from pathlib import Path
import shutil
from app.models.entities import Repository
from app.core.config import settings


def bootstrap(db):
    app_root = Path(__file__).resolve().parents[3]
    root = (
        (app_root / settings.workspace_root).resolve()
        if not Path(settings.workspace_root).is_absolute()
        else Path(settings.workspace_root).resolve()
    )
    root.mkdir(parents=True, exist_ok=True)

    source = app_root / "data" / "sample_repo"
    target = root / "sample-repo"

    if source.exists() and not target.exists():
        shutil.copytree(source, target)

    target.mkdir(parents=True, exist_ok=True)

    main = target / "main.py"
    tests = target / "test_main.py"

    if not main.exists():
        main.write_text(
            "def add(a, b):\n    return a + b\n",
            encoding="utf-8",
        )

    if not tests.exists():
        tests.write_text(
            "from main import add\n\n\ndef test_add():\n    assert add(2, 3) == 5\n",
            encoding="utf-8",
        )

    existing = db.query(Repository).filter_by(name="sample-repo").first()

    if not existing:
        db.add(Repository(name="sample-repo", root_path=str(target)))
        db.commit()