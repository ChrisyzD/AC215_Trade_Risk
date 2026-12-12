"""ComposeRunner: a step that times out must not leave its container running, and a killed tick's containers are removed
by the next tick, only this pipeline's."""

import subprocess

from trade_risk_event_pipeline import runner as R


class Docker:
    """Stands in for subprocess.run: records the commands, answers `docker ps`, and can hang a compose run."""

    def __init__(self, hang=False, stale=()):
        self.cmds, self.hang, self.stale = [], hang, list(stale)

    def __call__(self, cmd, **kw):
        self.cmds.append(list(cmd))
        if cmd[:3] == ["docker", "compose", "--profile"] and self.hang:
            raise subprocess.TimeoutExpired(cmd, kw["timeout"], stderr="still working")
        if cmd[:3] == ["docker", "ps", "-a"]:
            return subprocess.CompletedProcess(cmd, 0, "\n".join(self.stale), "")
        return subprocess.CompletedProcess(cmd, 0, "ok", "")


def test_a_step_that_times_out_has_its_container_removed(monkeypatch, tmp_path):
    d = Docker(hang=True)
    monkeypatch.setattr(R.subprocess, "run", d)
    r = R.ComposeRunner(tmp_path, tmp_path / "data")
    res = r.run("event-extractor", ["day", "20261206"], timeout=5)
    assert res.timed_out and res.returncode == 124
    run = next(c for c in d.cmds if c[1] == "compose")
    name = run[run.index("--name") + 1]
    assert name.startswith(r.prefix + "-event-extractor-") and f"container {name} removed" in res.stderr
    assert ["docker", "rm", "-f", name] in d.cmds


def test_a_step_that_finishes_removes_nothing(monkeypatch, tmp_path):
    d = Docker()
    monkeypatch.setattr(R.subprocess, "run", d)
    assert R.ComposeRunner(tmp_path, tmp_path / "data").run("event-clustering", ["job"], timeout=5).ok
    assert not [c for c in d.cmds if c[:3] == ["docker", "rm", "-f"]]


def test_stale_containers_of_this_pipeline_only_are_removed(monkeypatch, tmp_path):
    r = R.ComposeRunner(tmp_path, tmp_path / "data")
    other = R.ComposeRunner(tmp_path, tmp_path / "elsewhere")
    d = Docker(stale=[f"{r.prefix}-event-clustering-1-2", f"{other.prefix}-event-clustering-1-2", "postgres"])
    monkeypatch.setattr(R.subprocess, "run", d)
    assert r.cleanup_stale() == [f"{r.prefix}-event-clustering-1-2"]
    assert [c for c in d.cmds if c[:3] == ["docker", "rm", "-f"]] == [["docker", "rm", "-f", f"{r.prefix}-event-clustering-1-2"]]
    assert r.prefix != other.prefix


def test_without_docker_cleanup_does_nothing(monkeypatch, tmp_path):
    def gone(*a, **k):
        raise FileNotFoundError("docker")

    monkeypatch.setattr(R.subprocess, "run", gone)
    assert R.ComposeRunner(tmp_path, tmp_path / "data").cleanup_stale() == []
