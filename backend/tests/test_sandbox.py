from pathlib import Path
from app.sandbox.executor import SandboxExecutor

def test_sandbox_refuses_unsafe_host_execution(monkeypatch,tmp_path):
    monkeypatch.setattr('shutil.which',lambda _:None)
    code,out=SandboxExecutor().run_python_tests(Path(tmp_path))
    assert code==125 and 'refusing unsafe host execution' in out
