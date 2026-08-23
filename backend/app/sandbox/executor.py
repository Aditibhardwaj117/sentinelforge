import os
import shutil
import subprocess
import uuid
from pathlib import Path

from app.services.security import allowed_patch_path


class SandboxExecutor:
    def __init__(self, timeout=10, max_output=65536):
        self.timeout = timeout
        self.max_output = max_output
        self.volume_name = os.getenv("SANDBOX_VOLUME", "sentinelforge_sandbox_workspaces")
        self.shared_root = Path(os.getenv("SANDBOX_SHARED_ROOT", "/sandbox-workspaces"))

    def _validate_workspace(self, workspace: Path):
        root = workspace.resolve()
        if not root.is_dir():
            raise ValueError("Workspace directory does not exist")
        for item in root.rglob("*"):
            if item.is_symlink():
                raise ValueError("Symlinks are not permitted in sandbox workspaces")
        return root

    def run_python_tests(self, workspace: Path, diff: str = ""):
        root = self._validate_workspace(workspace)
        if len(diff.encode("utf-8")) > 256 * 1024:
            return 400, "PATCH REJECTED: patch is too large."

        docker = shutil.which("docker")
        if not docker:
            return 125, "SANDBOX UNAVAILABLE: Docker CLI is unavailable inside the API container; refusing unsafe host execution."

        task_dir = self.shared_root / f"task-{uuid.uuid4().hex}"
        try:
            task_dir.mkdir(parents=True, exist_ok=False)
            shutil.copytree(root, task_dir, dirs_exist_ok=True, symlinks=False)
            try:
                if diff:
                    self._apply_diff(task_dir, diff)
            except ValueError as exc:
                return 400, f"PATCH REJECTED: {exc}"

            rel = task_dir.relative_to(self.shared_root).as_posix()
            cmd = [
                docker, "run", "--rm", "--network", "none",
                "--memory", "256m", "--cpus", "0.5", "--pids-limit", "64",
                "--read-only", "--tmpfs", "/tmp:rw,noexec,nosuid,size=64m",
                "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
                "-v", f"{self.volume_name}:/sandbox-workspaces:rw",
                "-w", f"/sandbox-workspaces/{rel}",
                "sentinelforge-sandbox:latest", "python", "-m", "pytest", "-q",
            ]
            try:
                proc = subprocess.run(
                    cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                    text=True, timeout=self.timeout, shell=False,
                    env={"PATH": "/usr/bin:/usr/local/bin:/bin", "PYTHONUNBUFFERED": "1"},
                )
                return proc.returncode, proc.stdout[:self.max_output]
            except FileNotFoundError:
                return 125, "SANDBOX UNAVAILABLE: Docker CLI was not found inside the API container."
            except subprocess.TimeoutExpired as exc:
                out = exc.stdout or ""
                if isinstance(out, bytes):
                    out = out.decode(errors="replace")
                return 124, out[:self.max_output] + "\nSANDBOX TIMEOUT"
        finally:
            shutil.rmtree(task_dir, ignore_errors=True)

    @staticmethod
    def _apply_diff(workspace: Path, diff: str):
        if not diff.strip():
            return
        lines = diff.splitlines()
        patch_files = []
        for line in lines:
            if line.startswith(("--- ", "+++ ")):
                name = line[4:].split("\t", 1)[0].strip()
                if name.startswith(("a/", "b/")):
                    name = name[2:]
                if name not in {"/dev/null", "dev/null"} and not allowed_patch_path(name):
                    raise ValueError(f"Unsafe or unsupported patch path: {name}")
                if name not in {"/dev/null", "dev/null"}:
                    patch_files.append(name)
        if not patch_files:
            raise ValueError("Patch contains no file changes")
        if len(set(patch_files)) > 10:
            raise ValueError("Patch changes too many files")
        patch = shutil.which("patch")
        if not patch:
            raise ValueError("Patch utility unavailable in API container")
        proc = subprocess.run(
            [patch, "-p1", "--batch", "--forward", "--reject-file=-", "--no-backup-if-mismatch"],
            input=diff, text=True, cwd=workspace, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            timeout=5, shell=False, env={"PATH": "/usr/bin:/bin"},
        )
        if proc.returncode != 0:
            raise ValueError(f"Patch application failed: {proc.stdout[:4000]}")
