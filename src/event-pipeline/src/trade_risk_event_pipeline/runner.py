"""How a step is run. The tick talks to a Runner; tests pass a fake, the VM uses compose."""

import hashlib
import os
import subprocess
import time
from dataclasses import dataclass


@dataclass
class Result:
    returncode: int
    stdout: str = ""
    stderr: str = ""
    seconds: float = 0.0
    timed_out: bool = False

    @property
    def ok(self) -> bool:
        return self.returncode == 0

    @property
    def refused(self) -> bool:
        """A deliberate refusal (a gate, an input contract): trying again cannot change it."""
        return self.returncode == 2 or "refused:" in self.stderr


class ComposeRunner:
    """`docker compose --profile events run --rm -T SERVICE ARGS` from the repository, so the extractor and the clustering
    job run in their own images with their own mounts (docker-compose.yml). The data folder and the result folders come
    from the environment the compose file already reads."""

    def __init__(self, repo_dir, data_dir, env: dict | None = None):
        self.repo_dir, self.data_dir = repo_dir, data_dir
        d = str(data_dir)
        # every container this pipeline starts is named events-<data dir hash>-<service>-..., so a timeout or a crashed tick
        # removes its own containers and nothing else on the host
        self.prefix = "events-" + hashlib.sha1(d.encode()).hexdigest()[:8]
        self.env = {**os.environ, "PIPELINE_DATA_DIR": d, "CLUSTERING_INPUT_DIR": d,
                    "CLUSTERING_RESULTS_DIR": f"{d}/clusters", "CLUSTERING_WORK_DIR": f"{d}/clustering-work",
                    "GROUPING_DIR": f"{d}/grouping", **(env or {})}

    def run(self, service: str, args: list[str], timeout: int, entrypoint: str | None = None) -> Result:
        """`entrypoint` replaces the image's (for `python -m module` steps)."""
        name = f"{self.prefix}-{service}-{os.getpid()}-{int(time.time() * 1000)}"
        cmd = ["docker", "compose", "--profile", "events", "run", "--rm", "-T", "--name", name,
               *(["--entrypoint", entrypoint] if entrypoint else []), service, *args]
        return self._run(cmd, timeout, container=name)

    def cleanup_stale(self) -> list[str]:
        """Remove containers of this pipeline left behind by a tick that was killed (the tick lock is held, so none is
        running legitimately). Returns their names."""
        try:
            p = subprocess.run(["docker", "ps", "-a", "--filter", f"name=^{self.prefix}-", "--format", "{{.Names}}"],
                               capture_output=True, text=True, timeout=30)
        except (OSError, subprocess.TimeoutExpired):
            return []
        names = [n for n in p.stdout.split() if n.startswith(self.prefix + "-")] if p.returncode == 0 else []
        for n in names:
            self._remove(n)
        return names

    def _remove(self, name: str) -> None:
        try:
            subprocess.run(["docker", "rm", "-f", name], capture_output=True, text=True, timeout=60)
        except (OSError, subprocess.TimeoutExpired):
            pass

    def host(self, cmd: list[str], timeout: int) -> Result:
        """A command on the host (the GCS copy of a published revision), not in a container."""
        return self._run(cmd, timeout)

    def _run(self, cmd: list[str], timeout: int, container: str | None = None) -> Result:
        t = time.monotonic()
        try:
            p = subprocess.run(cmd, cwd=self.repo_dir, env=self.env, capture_output=True, text=True, timeout=timeout)
            return Result(p.returncode, p.stdout, p.stderr[-4000:], round(time.monotonic() - t, 1))
        except subprocess.TimeoutExpired as e:
            # killing `docker compose run` leaves its container running: remove this step's container
            if container:
                self._remove(container)
            return Result(124, "", f"timed out after {timeout}s{f' (container {container} removed)' if container else ''}: "
                          f"{(e.stderr or '')[-1000:] if isinstance(e.stderr, str) else ''}",
                          round(time.monotonic() - t, 1), True)
        except OSError as e:
            return Result(127, "", f"cannot start {cmd[0]}: {e}", round(time.monotonic() - t, 1))
