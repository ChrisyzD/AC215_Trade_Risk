"""The registry against a stand-in for Vertex AI's Model Registry (no GCP): the gate, versions and the alias."""

import pytest

from trade_risk_training import config, registry, storage, train


class FakeVertex:
    """What registry.Vertex does, in memory: versions numbered 1, 2, ... ; `default` follows the newest upload; an
    alias can be on one version only (adding it to a second one is refused, as the test of move_alias's order)."""

    model_name = "projects/p/locations/us-central1/models/jev-student"

    def __init__(self):
        self.versions: list[dict] = []

    def get(self, version):
        for v in self.versions:
            if v["version"] == version or version in v["aliases"]:
                return dict(v, aliases=list(v["aliases"]))
        return None

    def exists(self):
        return bool(self.versions)

    def find(self, run_label):
        return next((self.get(v["version"]) for v in self.versions if v["labels"]["run_id"] == run_label), None)

    def upload(self, artifact_uri, serving_image, labels, description, first):
        assert first == (not self.versions)
        for v in self.versions:
            v["aliases"] = [a for a in v["aliases"] if a != "default"]
        v = {"version": str(len(self.versions) + 1), "aliases": ["default"], "artifact_uri": artifact_uri,
             "labels": labels, "image": serving_image, "description": description}
        self.versions.append(v)
        return self.get(v["version"])

    def move_alias(self, alias, to_version, from_version):
        for v in self.versions:
            if v["version"] == from_version and from_version != to_version:
                v["aliases"].remove(alias)
        for v in self.versions:
            if v["version"] == to_version and alias not in v["aliases"]:
                assert not any(alias in o["aliases"] for o in self.versions), "alias still on another version"
                v["aliases"].append(alias)


@pytest.fixture
def vx(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "registry_uri", lambda: str(tmp_path / "registry"))
    return FakeVertex()


def fake_run(tmp_path, run_id: str, recall: float, weeks=("20261005",)) -> str:
    uri = str(tmp_path / "runs" / run_id)
    storage.write_json(f"{uri}/run.json", {"run_id": run_id, "kind": "tfidf", "snapshot": "s1",
                                           "environment": {"code_version": "abc1234"}})
    storage.write_json(f"{uri}/metrics_val.json", {"run_id": run_id, "kind": "tfidf", "weeks": list(weeks),
                                                   "student": {"recall": recall, "budget": config.BUDGET},
                                                   "jev": {"recall": 0.97}})
    storage.write_json(f"{uri}/bundle/metadata.json", {"threshold": 0.5})
    storage.write_bytes(f"{uri}/bundle/model.joblib", b"model")
    return uri


def test_gate_then_the_champion_moves_only_forward(tmp_path, vx):
    low = registry.register(fake_run(tmp_path, "a", 0.85), "img:1", vx)
    assert not low["registered"] and "< 0.9" in low["reason"] and not vx.versions
    first = registry.register(fake_run(tmp_path, "b", 0.93), "img:1", vx)
    assert first["registered"] and first["previous"] is None and first["version"] == "1"
    c = registry.champion(vx)
    assert c["run_id"] == "b" and c["recall"] == 0.93 and c["aliases"] == ["default", "champion"]
    assert (tmp_path / "registry" / "runs" / "b" / "bundle" / "model.joblib").read_bytes() == b"model"
    assert c["artifact_uri"] == str(tmp_path / "registry" / "runs" / "b" / "bundle")
    worse = registry.register(fake_run(tmp_path, "c", 0.91), "img:1", vx)
    assert not worse["registered"] and "below the champion's 0.9300 (version 1, b)" in worse["reason"]
    better = registry.register(fake_run(tmp_path, "d", 0.95), "img:2", vx)
    assert better["registered"] and better["previous"] == "1" and better["version"] == "2"
    assert registry.champion(vx)["run_id"] == "d" and vx.get("1")["aliases"] == []
    v2 = vx.get("2")
    assert v2["image"] == "img:2" and v2["labels"] == {"run_id": "d", "kind": "tfidf", "snapshot": "s1",
                                                       "commit": "abc1234", "val_week": "20261005"}
    assert "recall 0.9500 at the 12% budget on 20261005" in v2["description"]


def test_registering_again_uploads_nothing(tmp_path, vx):
    uri = fake_run(tmp_path, "b", 0.93)
    registry.register(uri, "img:1", vx)
    again = registry.register(uri, "img:1", vx)
    assert again == {"run_id": "b", "registered": True, "version": "1", "reason": "already the champion"}
    assert len(vx.versions) == 1


def test_the_gate_compares_only_the_same_validation_week(tmp_path, vx):
    registry.register(fake_run(tmp_path, "b", 0.93), "img:1", vx)
    d = registry.decide(fake_run(tmp_path, "e", 0.99, weeks=("20261012",)), vx)
    assert not d["passed"] and "not comparable" in d["reason"] and d["champion"]["run_id"] == "b"
    assert registry.decide(fake_run(tmp_path, "f", 0.99), vx)["passed"]


def test_labels_are_what_vertex_accepts():
    assert registry.label("minilm-20261112T175100Z-4919e8") == "minilm-20261112t175100z-4919e8"
    assert registry.label("x" * 80) == "x" * 63 and registry.label("a.b/c") == "a-b-c"


def test_a_real_run_can_be_registered(snap_dir, tmp_path, vx, monkeypatch):
    monkeypatch.setattr(registry, "GATE_RECALL", 0.0)              # the synthetic week's recall is capped near 0.24
    uri = train.train("tfidf", str(snap_dir), str(tmp_path / "runs"), "tfidf-real", {"min_df": 1})
    train.evaluate(uri)
    out = registry.register(uri, "img:1", vx)
    assert out["registered"] and registry.champion(vx)["run_id"] == "tfidf-real"
