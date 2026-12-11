"""A 'world' is an Archil sandbox holding the project, its dependencies and a
pristine copy of the starting tree. Forking a world gives each agent an
identical, isolated copy in about a second — that is what makes best-of-N
attempts cheap and safe."""
from __future__ import annotations

import base64
import io
import shlex
import tarfile
import tempfile
from dataclasses import dataclass
from pathlib import Path

import archil

WORKDIR = "/work"
BASELINE = "/baseline"
DEFAULT_IMAGE = "python:3.12-slim"
EXEC_TIMEOUT_S = 600
SKIP_DIRS = {".git", ".venv", "__pycache__", ".pytest_cache", "node_modules"}
MAX_FILE_BYTES = 60_000


@dataclass
class RunResult:
    exit_code: int
    output: str


class World:
    def __init__(self, sandbox: "archil.Sandbox") -> None:
        self.sandbox = sandbox

    @property
    def id(self) -> str:
        return self.sandbox.id

    def run(self, command: str, timeout_s: int = EXEC_TIMEOUT_S) -> RunResult:
        res = self.sandbox.exec(f"cd {WORKDIR} && {command}", timeout_seconds=timeout_s)
        out = (getattr(res, "stdout", "") or "") + (getattr(res, "stderr", "") or "")
        return RunResult(exit_code=res.exit_code, output=out)

    def list_files(self) -> list[str]:
        prune = " -o ".join(f"-name {shlex.quote(d)}" for d in sorted(SKIP_DIRS))
        res = self.run(f"find . \\( {prune} \\) -prune -o -type f -print | sed 's|^./||' | sort")
        return [line for line in res.output.splitlines() if line]

    def read(self, path: str) -> str:
        res = self.run(f"head -c {MAX_FILE_BYTES} -- {shlex.quote(path)}")
        if res.exit_code != 0:
            raise FileNotFoundError(path)
        return res.output

    def write(self, path: str, content: str) -> None:
        if path.startswith("/") or ".." in Path(path).parts:
            raise ValueError(f"refusing path outside the project: {path}")
        b64 = base64.b64encode(content.encode()).decode()
        # Content goes as base64 so quotes and newlines in code cannot break the shell.
        cmd = f"mkdir -p \"$(dirname {shlex.quote(path)})\" && echo {b64} | base64 -d > {shlex.quote(path)}"
        res = self.run(cmd)
        if res.exit_code != 0:
            raise RuntimeError(f"write {path} failed: {res.output[:300]}")

    def diff(self) -> str:
        excludes = " ".join(f"--exclude={shlex.quote(d)}" for d in sorted(SKIP_DIRS))
        res = self.sandbox.exec(f"cd / && diff -ruN {excludes} {BASELINE.lstrip('/')} {WORKDIR.lstrip('/')}")
        return (getattr(res, "stdout", "") or "")

    def fork(self, name: str) -> "World":
        return World(self.sandbox.fork(name=name))

    def delete(self) -> None:
        self.sandbox.delete()


def _tar_project(project: Path) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for path in sorted(project.rglob("*")):
            rel = path.relative_to(project)
            if any(part in SKIP_DIRS for part in rel.parts) or not path.is_file():
                continue
            tar.add(path, arcname=str(rel))
    return buf.getvalue()


def create_world(project: Path, setup: str | None, name: str, image: str = DEFAULT_IMAGE) -> World:
    """Boot a sandbox, upload the project, run setup, and freeze a baseline copy."""
    sandbox = archil.create_sandbox(name=name, base_image=image, labels={"app": "tryout"})
    world = World(sandbox)
    with tempfile.NamedTemporaryFile(suffix=".tar.gz") as tmp:
        tmp.write(_tar_project(project))
        tmp.flush()
        sandbox.files.upload_file(tmp.name, "/tmp/project.tar.gz")
    boot = sandbox.exec(f"mkdir -p {WORKDIR} && tar -xzf /tmp/project.tar.gz -C {WORKDIR}", timeout_seconds=EXEC_TIMEOUT_S)
    if boot.exit_code != 0:
        raise RuntimeError(f"upload failed: {boot.stderr[:300]}")
    if setup:
        res = world.run(setup)
        if res.exit_code != 0:
            raise RuntimeError(f"setup failed ({res.exit_code}): {res.output[-800:]}")
    freeze = sandbox.exec(f"cp -a {WORKDIR} {BASELINE}")
    if freeze.exit_code != 0:
        raise RuntimeError(f"baseline copy failed: {freeze.stderr[:300]}")
    return world
