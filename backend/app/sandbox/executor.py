import os
import re
import shutil
import subprocess
import uuid
from pathlib import Path

from app.services.security import allowed_patch_path


class SandboxExecutor:
    def __init__(self, timeout=10, max_output=65536):
        self.timeout = timeout
        self.max_output = max_output

        self.volume_name = os.getenv(
            "SANDBOX_VOLUME",
            "sentinelforge_sandbox_workspaces",
        )

        self.shared_root = Path(
            os.getenv(
                "SANDBOX_SHARED_ROOT",
                "/sandbox-workspaces",
            )
        )

        self.docker_enabled = (
            os.getenv(
                "SANDBOX_DOCKER_ENABLED",
                "true",
            ).lower()
            in {"1", "true", "yes", "on"}
        )

    def _validate_workspace(self, workspace: Path):
        root = workspace.resolve()

        if not root.is_dir():
            raise ValueError(
                "Workspace directory does not exist"
            )

        for item in root.rglob("*"):
            if item.is_symlink():
                raise ValueError(
                    "Symlinks are not permitted in sandbox workspaces"
                )

        return root

    def run_python_tests(
        self,
        workspace: Path,
        diff: str = "",
    ):
        root = self._validate_workspace(workspace)

        if len(diff.encode("utf-8")) > 256 * 1024:
            return (
                400,
                "PATCH REJECTED: patch is too large.",
            )

        # Docker mode.
        #
        # Docker is the default and is required when enabled.
        # Never fall back to unsafe host execution if Docker
        # is unavailable.
        if self.docker_enabled:
            docker = shutil.which("docker")

            if not docker:
                return (
                    125,
                    "SANDBOX UNAVAILABLE: Docker CLI is unavailable "
                    "inside the API container; refusing unsafe host execution.",
                )

            try:
                subprocess.run(
                    [docker, "info"],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=3,
                    check=True,
                )

                return self._run_docker_tests(
                    root,
                    diff,
                    docker,
                )

            except (
                subprocess.SubprocessError,
                OSError,
            ):
                return (
                    125,
                    "SANDBOX UNAVAILABLE: Docker daemon is unavailable; "
                    "refusing unsafe host execution.",
                )

        # Cloud/Render fallback.
        #
        # This mode is explicitly enabled with:
        #
        # SANDBOX_DOCKER_ENABLED=false
        #
        # Never execute against the real repository.
        # A disposable copy is created first.
        task_dir = (
            self.shared_root
            / f"task-{uuid.uuid4().hex}"
        )

        try:
            task_dir.mkdir(
                parents=True,
                exist_ok=False,
            )

            shutil.copytree(
                root,
                task_dir,
                dirs_exist_ok=True,
                symlinks=False,
            )

            try:
                if diff:
                    self._apply_diff(
                        task_dir,
                        diff,
                    )

            except ValueError as exc:
                return (
                    400,
                    f"PATCH REJECTED: {exc}",
                )

            env = {
                "PATH": "/usr/local/bin:/usr/bin:/bin",
                "PYTHONUNBUFFERED": "1",
                "PYTHONDONTWRITEBYTECODE": "1",
            }

            try:
                proc = subprocess.run(
                    [
                        "python",
                        "-m",
                        "pytest",
                        "-q",
                    ],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    timeout=self.timeout,
                    cwd=task_dir,
                    env=env,
                    shell=False,
                )

                return (
                    proc.returncode,
                    proc.stdout[: self.max_output],
                )

            except subprocess.TimeoutExpired as exc:
                out = exc.stdout or ""

                if isinstance(out, bytes):
                    out = out.decode(
                        errors="replace"
                    )

                return (
                    124,
                    out[: self.max_output]
                    + "\nSANDBOX TIMEOUT",
                )

            except FileNotFoundError:
                return (
                    125,
                    "SANDBOX UNAVAILABLE: pytest/Python "
                    "is unavailable inside the API container.",
                )

        finally:
            shutil.rmtree(
                task_dir,
                ignore_errors=True,
            )

    def _run_docker_tests(
        self,
        root: Path,
        diff: str,
        docker: str,
    ):
        task_dir = (
            self.shared_root
            / f"task-{uuid.uuid4().hex}"
        )

        try:
            task_dir.mkdir(
                parents=True,
                exist_ok=False,
            )

            shutil.copytree(
                root,
                task_dir,
                dirs_exist_ok=True,
                symlinks=False,
            )

            try:
                if diff:
                    self._apply_diff(
                        task_dir,
                        diff,
                    )

            except ValueError as exc:
                return (
                    400,
                    f"PATCH REJECTED: {exc}",
                )

            rel = task_dir.relative_to(
                self.shared_root
            ).as_posix()

            cmd = [
                docker,
                "run",
                "--rm",
                "--network",
                "none",
                "--memory",
                "256m",
                "--cpus",
                "0.5",
                "--pids-limit",
                "64",
                "--read-only",
                "--tmpfs",
                "/tmp:rw,noexec,nosuid,size=64m",
                "--cap-drop",
                "ALL",
                "--security-opt",
                "no-new-privileges",
                "-v",
                f"{self.volume_name}:/sandbox-workspaces:rw",
                "-w",
                f"/sandbox-workspaces/{rel}",
                "sentinelforge-sandbox:latest",
                "python",
                "-m",
                "pytest",
                "-q",
            ]

            try:
                proc = subprocess.run(
                    cmd,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    timeout=self.timeout,
                    shell=False,
                    env={
                        "PATH": "/usr/bin:/usr/local/bin:/bin",
                        "PYTHONUNBUFFERED": "1",
                    },
                )

                return (
                    proc.returncode,
                    proc.stdout[: self.max_output],
                )

            except subprocess.TimeoutExpired as exc:
                out = exc.stdout or ""

                if isinstance(out, bytes):
                    out = out.decode(
                        errors="replace"
                    )

                return (
                    124,
                    out[: self.max_output]
                    + "\nSANDBOX TIMEOUT",
                )

            except FileNotFoundError:
                return (
                    125,
                    "SANDBOX UNAVAILABLE: Docker CLI "
                    "was not found.",
                )

        finally:
            shutil.rmtree(
                task_dir,
                ignore_errors=True,
            )

    @staticmethod
    def _apply_diff(
        workspace: Path,
        diff: str,
    ):
        if not diff.strip():
            return

        lines = diff.splitlines(
            keepends=True
        )

        patch_files = []
        i = 0

        # Validate patch file names first.
        while i < len(lines):
            line = lines[i]

            if line.startswith("--- "):
                old_name = (
                    line[4:]
                    .split("\t", 1)[0]
                    .strip()
                )

                if (
                    i + 1 >= len(lines)
                    or not lines[i + 1].startswith(
                        "+++ "
                    )
                ):
                    raise ValueError(
                        "Malformed unified diff"
                    )

                new_name = (
                    lines[i + 1][4:]
                    .split("\t", 1)[0]
                    .strip()
                )

                old_name = (
                    old_name[2:]
                    if old_name.startswith("a/")
                    else old_name
                )

                new_name = (
                    new_name[2:]
                    if new_name.startswith("b/")
                    else new_name
                )

                for name in (
                    old_name,
                    new_name,
                ):
                    if name not in {
                        "/dev/null",
                        "dev/null",
                    }:
                        if not allowed_patch_path(
                            name
                        ):
                            raise ValueError(
                                "Unsafe or unsupported "
                                f"patch path: {name}"
                            )

                if new_name not in {
                    "/dev/null",
                    "dev/null",
                }:
                    patch_files.append(
                        new_name
                    )

                i += 2
                continue

            i += 1

        if not patch_files:
            raise ValueError(
                "Patch contains no file changes"
            )

        if len(set(patch_files)) > 10:
            raise ValueError(
                "Patch changes too many files"
            )

        # Apply the unified diff using Python.
        i = 0

        while i < len(lines):
            if not lines[i].startswith("--- "):
                i += 1
                continue

            old_name = (
                lines[i][4:]
                .split("\t", 1)[0]
                .strip()
            )

            new_name = (
                lines[i + 1][4:]
                .split("\t", 1)[0]
                .strip()
            )

            old_name = (
                old_name[2:]
                if old_name.startswith("a/")
                else old_name
            )

            new_name = (
                new_name[2:]
                if new_name.startswith("b/")
                else new_name
            )

            if new_name in {
                "/dev/null",
                "dev/null",
            }:
                raise ValueError(
                    "File deletion patches are not supported"
                )

            target = workspace / new_name

            if not target.resolve().is_relative_to(
                workspace.resolve()
            ):
                raise ValueError(
                    "Patch escapes workspace"
                )

            if not target.exists():
                raise ValueError(
                    f"Patch target does not exist: {new_name}"
                )

            original = target.read_text(
                encoding="utf-8"
            ).splitlines(
                keepends=True
            )

            i += 2
            hunks = []

            while (
                i < len(lines)
                and not lines[i].startswith("--- ")
            ):
                if lines[i].startswith("@@ "):
                    header = lines[i].strip()

                    match = re.match(
                        r"@@ -(\d+)(?:,\d+)? "
                        r"\+(\d+)(?:,\d+)? @@",
                        header,
                    )

                    if not match:
                        raise ValueError(
                            f"Invalid patch hunk header: {header}"
                        )

                    old_start = int(
                        match.group(1)
                    )

                    i += 1
                    hunk = []

                    while (
                        i < len(lines)
                        and not lines[i].startswith(
                            "@@ "
                        )
                        and not lines[i].startswith(
                            "--- "
                        )
                    ):
                        hunk.append(lines[i])
                        i += 1

                    hunks.append(
                        (
                            old_start,
                            hunk,
                        )
                    )

                else:
                    i += 1

            result = []
            source_index = 0

            for old_start, hunk in hunks:
                hunk_start = old_start - 1

                if (
                    hunk_start < source_index
                    or hunk_start > len(original)
                ):
                    raise ValueError(
                        "Patch hunk is outside target file"
                    )

                result.extend(
                    original[
                        source_index:hunk_start
                    ]
                )

                source_index = hunk_start

                for patch_line in hunk:
                    if not patch_line:
                        continue

                    marker = patch_line[0]
                    content = patch_line[1:]

                    if marker == " ":
                        if (
                            source_index
                            >= len(original)
                            or original[source_index]
                            != content
                        ):
                            raise ValueError(
                                "Patch context does not "
                                "match target"
                            )

                        result.append(
                            original[source_index]
                        )
                        source_index += 1

                    elif marker == "-":
                        if (
                            source_index
                            >= len(original)
                            or original[source_index]
                            != content
                        ):
                            raise ValueError(
                                "Patch removal does not "
                                "match target"
                            )

                        source_index += 1

                    elif marker == "+":
                        result.append(content)

                    elif marker == "\\":
                        continue

                    else:
                        raise ValueError(
                            "Unsupported patch line: "
                            f"{patch_line[:40]}"
                        )

            result.extend(
                original[source_index:]
            )

            target.write_text(
                "".join(result),
                encoding="utf-8",
            )