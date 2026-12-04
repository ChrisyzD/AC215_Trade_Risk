"""event_versions, offline: a release's files go to immutable paths named by run id (or content hash), uploads never
replace, an alias is never reused, and the W&B artifact holds only gs:// references plus the release record. The
storage root is a local folder (layer2_eval.gcs treats a non-gs:// path as one) and wandb is a fake."""

import json

import pandas as pd
import pytest

from trade_risk_processor import event_versions as ev
from trade_risk_processor import runs


def _run(day_dir, rows):
    rid = runs.new_run_id()
    tmp = runs.begin(day_dir, rid)
    pd.DataFrame({"article_id": [f"a{i}" for i in range(rows)], "text": ["body"] * rows}).to_parquet(tmp / "x.parquet")
    runs.publish(day_dir, tmp, {"run_id": rid, "created_at": runs.now(), "code_version": "test",
                                "dataset": "demo", "settings": {"prompt_version": "p1", "prompt_sha256": "abc"},
                                "upstream_run": {"run_id": "r0", "manifest_sha256": "f"},
                                "outputs": {"x.parquet": {"rows": rows, "sha256": runs.sha256(tmp / "x.parquet")}}})
    return rid


class FakeWandb:
    def __init__(self):
        self.used, self.logged, self.refs = [], [], []
        outer = self

        class Artifact:
            def __init__(self, name, type, description, metadata):
                self.name, self.type, self.metadata = name, type, metadata

            def add_reference(self, uri, name, checksum):
                outer.refs.append((uri, name))

        class Run:
            def use_artifact(self, a):
                outer.used.append(a)

            def log_artifact(self, a, aliases):
                outer.logged.append((a.name, a.type, aliases, a.metadata))

            def finish(self):
                pass

        self.Artifact, self._run = Artifact, Run()

    def init(self, **kw):
        return self._run


@pytest.fixture
def setup(tmp_path, monkeypatch):
    data, store = tmp_path / "data", tmp_path / "store"
    ev_dir = data / "events"
    rid = _run(ev_dir / "demo" / "20261012", 3)
    (ev_dir / "splits").mkdir(parents=True)
    (ev_dir / "splits" / "PARTITIONS.json").write_text('{"train": ["a0"]}')
    monkeypatch.setattr(ev.proc, "DATA_DIR", data)
    monkeypatch.setattr(ev, "ROOT", str(store))
    monkeypatch.setattr(ev, "releases", lambda: {"demo-set": {"v1": {
        "paths": [f"demo/20261012/runs/{rid}", "splits/PARTITIONS.json"], "upstream": ["up:v0"], "note": "n",
        "role": "demo-role"}}})
    return ev_dir, store, rid


def test_plan_targets_are_immutable_paths_with_hashes(setup):
    ev_dir, store, rid = setup
    p = ev.plan("demo-set", "v1")
    uris = [f["uri"] for f in p["files"]]
    assert uris[0] == f"{store}/demo-set/demo/20261012/runs/{rid}/x.parquet"
    assert uris[1].endswith(f"/{rid}/manifest.json")                                 # a run's manifest last
    h = runs.sha256(ev_dir / "splits/PARTITIONS.json")
    assert uris[2] == f"{store}/demo-set/splits/sha256-{h[:12]}/PARTITIONS.json"
    assert p["files_with_text_columns"] == {"x.parquet": ["text"]} and p["runs"][0]["prompt_sha256"] == "abc"
    assert p["runs"][0]["lineage"] == {"upstream_run": "r0"} and p["runs"][0]["rows"] == {"x.parquet": 3}


def test_push_needs_execute_uploads_once_and_logs_references(setup):
    ev_dir, store, rid = setup
    with pytest.raises(SystemExit, match="--execute"):
        ev.push("demo-set", "v1")
    assert not store.exists()
    w = FakeWandb()
    out = ev.push("demo-set", "v1", execute=True, qc={"valid": 1.0}, wandb_module=w)
    assert out["uploaded"] == 3 and out["kept"] == 0 and out["verified"] == 3
    rec = json.loads((store / "demo-set/releases/v1.json").read_text())
    assert rec["qc"] == {"valid": 1.0} and rec["n_files"] == 3 and rec["role"] == "demo-role"
    # the upstream release is not published: no W&B lineage link, recorded instead
    assert w.used == [] and rec["upstream_unpublished"] == ["up:v0"]
    assert w.logged[0][:3] == ("demo-set", "dataset", ["v1"])
    assert len(w.refs) == 4 and all(u.startswith(str(store)) for u, _ in w.refs)       # references only
    with pytest.raises(SystemExit, match="never reused"):
        ev.push("demo-set", "v1", execute=True, wandb_module=FakeWandb())


def test_lineage_links_only_published_upstream_releases(setup):
    ev_dir, store, rid = setup
    (store / "up/releases").mkdir(parents=True)
    (store / "up/releases/v0.json").write_text("{}")
    w = FakeWandb()
    ev.push("demo-set", "v1", execute=True, wandb_module=w)
    assert w.used == ["up:v0"] and json.loads((store / "demo-set/releases/v1.json").read_text())["upstream_unpublished"] == []


def test_existing_objects_are_kept_when_equal_and_refused_when_not(setup):
    ev_dir, store, rid = setup
    (store / "demo-set/releases").mkdir(parents=True)
    first = ev.plan("demo-set", "v1")["files"][0]
    dest = store / first["uri"].removeprefix(f"{store}/")
    dest.parent.mkdir(parents=True)
    dest.write_bytes((ev_dir / first["path"]).read_bytes())
    out = ev.push("demo-set", "v1", execute=True, wandb_module=FakeWandb())
    assert out["kept"] == 1 and out["uploaded"] == 2
    (store / "demo-set/releases/v1.json").unlink()
    dest.write_bytes(b"other")
    with pytest.raises(SystemExit, match="other content"):
        ev.push("demo-set", "v1", execute=True, wandb_module=FakeWandb())


def test_a_run_that_does_not_match_its_manifest_is_refused(setup):
    ev_dir, _, rid = setup
    pd.DataFrame({"article_id": ["z"], "text": ["t"]}).to_parquet(ev_dir / f"demo/20261012/runs/{rid}/x.parquet")
    with pytest.raises(SystemExit, match="do not match the manifest"):
        ev.plan("demo-set", "v1")
