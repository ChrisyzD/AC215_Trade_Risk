"""The paths that run without torch but were only exercised against GCP: the ONNX bundle as serving loads it (a tiny
hand-built ONNX graph and tokenizer), GCS files (an in-memory bucket), the Model Registry wrapper (a stand-in for the
aiplatform SDK), job submission and the CLI. No GCP, no network."""

import json
import sys
from types import ModuleType, SimpleNamespace

import numpy as np
import pandas as pd
import pytest
from google.api_core.exceptions import NotFound, PreconditionFailed

from trade_risk_training import cli, config, predict, registry, storage, vertex
from trade_risk_training.transformer import outputs

# ---- an ONNX bundle without torch ----------------------------------------------------------------------------------------

W = np.array([[0.5, -0.2, 0.1, 0.3]], dtype=np.float32)       # logits = (number of tokens) x W
MAX_LEN = 8


def onnx_bundle(d, texts=("tariffs on steel", "port strike halts shipping today")):
    import onnx
    from onnx import TensorProto, helper, numpy_helper
    from tokenizers import Tokenizer, models, pre_tokenizers
    d.mkdir(parents=True, exist_ok=True)
    words = sorted({w for t in texts for w in t.split()})
    tok = Tokenizer(models.WordLevel({"[UNK]": 0, **{w: i for i, w in enumerate(words, 1)}}, unk_token="[UNK]"))
    tok.pre_tokenizer = pre_tokenizers.Whitespace()
    tok.save(str(d / "tokenizer.json"))
    g = helper.make_graph(
        [helper.make_node("Cast", ["attention_mask"], ["m"], to=TensorProto.FLOAT),
         helper.make_node("ReduceSum", ["m", "axes"], ["n"], keepdims=1),
         helper.make_node("MatMul", ["n", "W"], ["logits"])],
        "tiny", [helper.make_tensor_value_info("input_ids", TensorProto.INT64, ["b", "l"]),
                 helper.make_tensor_value_info("attention_mask", TensorProto.INT64, ["b", "l"])],
        [helper.make_tensor_value_info("logits", TensorProto.FLOAT, ["b", 4])],
        [numpy_helper.from_array(W, "W"), numpy_helper.from_array(np.array([1], dtype=np.int64), "axes")])
    model = helper.make_model(g, opset_imports=[helper.make_opsetid("", 13)])
    model.ir_version = 8
    onnx.save(model, str(d / "model.onnx"))
    (d / "student.json").write_text(json.dumps({"max_len": MAX_LEN}))
    (d / "metadata.json").write_text(json.dumps({"kind": "minilm", "threshold": 0.5}))
    expected = outputs(np.array([[min(len(t.split()), MAX_LEN)] for t in texts], dtype=np.float32) @ W)
    (d / "check.json").write_text(json.dumps({"texts": list(texts), **{k: v.tolist() for k, v in expected.items()}}))
    return d


def test_onnx_bundle_passes_its_check_and_scores_like_the_graph(tmp_path):
    meta, m = predict.load_bundle(onnx_bundle(tmp_path / "b"))
    assert meta["kind"] == "minilm" and m.check < 1e-6 and m.inputs == ["input_ids", "attention_mask"]
    long = " ".join(["word"] * 20)                              # truncated at max_len, batched with a short text
    m.batch = 1
    out = m.predict(["tariffs", long, "steel on"])
    want = outputs(np.array([[1], [MAX_LEN], [2]], dtype=np.float32) @ W)
    assert all(np.allclose(out[k], want[k]) for k in want)


def test_onnx_bundle_that_drifted_or_cannot_be_checked_is_refused(tmp_path):
    b = onnx_bundle(tmp_path / "b")
    chk = json.loads((b / "check.json").read_text())
    chk["trade_effect"][1] += 0.001
    (b / "check.json").write_text(json.dumps(chk))
    with pytest.raises(SystemExit, match="away from training"):
        predict.OnnxStudent(b)
    (b / "check.json").unlink()
    with pytest.raises(SystemExit, match="no check.json"):
        predict.OnnxStudent(b)


def test_predict_a_split_with_an_onnx_run(snap_dir, tmp_path):
    run = tmp_path / "runs" / "minilm-x"
    onnx_bundle(run / "bundle")
    storage.write_json(str(run / "run.json"), {"run_id": "minilm-x", "kind": "minilm"})
    res = predict.predict(str(run), str(snap_dir), "val", str(tmp_path / "out" / "p.parquet"))
    P = pd.read_parquet(tmp_path / "out" / "p.parquet")
    assert res["kind"] == "minilm" and res["rows"] == len(P) > 0 and res["check_max_abs_diff"] < 1e-6
    assert list(P.columns[:2]) == ["week", "row_id"] and 0 <= res["kept_share_of_rows_at_threshold"] <= 1


# ---- GCS, in memory -------------------------------------------------------------------------------------------------------

class FakeGCS:
    def __init__(self):
        self.objects: dict[str, bytes] = {}

    def bucket(self, b):
        gcs = self

        class Blob:
            def __init__(self, name):
                self.key = f"{b}/{name}"

            def exists(self):
                return self.key in gcs.objects

            def download_as_bytes(self):
                if self.key not in gcs.objects:
                    raise NotFound(self.key)
                return gcs.objects[self.key]

            def upload_from_string(self, data, if_generation_match=None):
                if if_generation_match == 0 and self.key in gcs.objects:
                    raise PreconditionFailed(self.key)
                gcs.objects[self.key] = data

            def download_to_filename(self, path):
                with open(path, "wb") as f:
                    f.write(self.download_as_bytes())
        return SimpleNamespace(blob=Blob)


@pytest.fixture
def gcs(monkeypatch):
    fake = FakeGCS()
    monkeypatch.setattr(storage, "_CLIENT", fake)
    return fake


def test_gcs_files_are_created_once(gcs, tmp_path):
    uri = "gs://bkt/runs/r1"
    assert not storage.exists(storage.join(uri, "run.json"))
    storage.write_json(storage.join(uri, "run.json"), {"run_id": "r1"})
    assert storage.exists(f"{uri}/run.json") and storage.read_json(f"{uri}/run.json") == {"run_id": "r1"}
    assert gcs.objects["bkt/runs/r1/run.json"].endswith(b"\n")
    with pytest.raises(PreconditionFailed):
        storage.write_bytes(f"{uri}/run.json", b"again")
    storage.write_bytes(f"{uri}/run.json", b"{}", create_only=False, if_generation_match=None)
    assert storage.read_json(f"{uri}/run.json") == {}
    (tmp_path / "local" / "sub").mkdir(parents=True)
    (tmp_path / "local" / "a.txt").write_bytes(b"a")
    (tmp_path / "local" / "sub" / "b.txt").write_bytes(b"b")
    storage.upload_dir(tmp_path / "local", "gs://bkt/up/")
    assert {k for k in gcs.objects if k.startswith("bkt/up")} == {"bkt/up/a.txt", "bkt/up/sub/b.txt"}
    got = storage.fetch("gs://bkt/up/sub/b.txt", tmp_path / "dl" / "b.txt")
    assert got.read_bytes() == b"b" and not list((tmp_path / "dl").glob(".*part"))
    assert storage.fetch(str(tmp_path / "local" / "a.txt"), tmp_path / "x") == tmp_path / "local" / "a.txt"


def test_local_files_are_created_once_and_copied(tmp_path):
    p = tmp_path / "d" / "f.json"
    storage.write_json(p, {"a": 1})
    with pytest.raises(FileExistsError):
        storage.write_json(p, {"a": 2})
    storage.write_json(p, {"a": 2}, create_only=False)
    storage.copy_local(p, tmp_path / "e" / "g.json")
    assert storage.read_json(tmp_path / "e" / "g.json") == {"a": 2} and len(storage.sha256(p)) == 64


def test_a_gcs_bundle_is_downloaded_by_name(gcs, tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CACHE_DIR", str(tmp_path / "cache"))
    uri = "gs://bkt/runs/tfidf-1"
    storage.write_json(f"{uri}/run.json", {"run_id": "tfidf-1", "kind": "tfidf"})
    for name in registry.bundle_files("tfidf"):
        storage.write_bytes(f"{uri}/bundle/{name}", name.encode())
    local = predict.fetch_bundle(uri)
    assert local == tmp_path / "cache" / "bundles" / "tfidf-1"
    assert sorted(p.name for p in local.iterdir()) == ["metadata.json", "model.joblib"]
    assert predict.fetch_bundle(str(tmp_path / "r")) == tmp_path / "r" / "bundle"


# ---- the Model Registry wrapper against a stand-in aiplatform ------------------------------------------------------------

class FakeAiplatform:
    """Model(name, version=...), Model.upload(...) and models.ModelRegistry(name), the calls registry.Vertex makes."""

    def __init__(self):
        self.versions: list[SimpleNamespace] = []
        self.calls: list = []
        aip = self

        class Model:
            def __new__(cls, name, version):
                for v in aip.versions:
                    if v.version_id == version or version in v.version_aliases:
                        return v
                raise NotFound(f"{name}@{version}")

            @staticmethod
            def upload(**kw):
                aip.calls.append(("upload", kw))
                for v in aip.versions:
                    v.version_aliases = [a for a in v.version_aliases if a != "default"]
                v = SimpleNamespace(version_id=str(len(aip.versions) + 1), version_aliases=["default"],
                                    uri=kw["artifact_uri"], labels=kw["labels"],
                                    versioned_resource_name=f"m@{len(aip.versions) + 1}")
                aip.versions.append(v)
                return v

        class ModelRegistry:
            def __init__(self, name):
                if not aip.versions:
                    raise NotFound(name)

            def list_versions(self, filter):
                run = filter.split('"')[1]
                return [v for v in aip.versions if v.labels.get("run_id") == run]

            def remove_version_aliases(self, aliases, version):
                aip.calls.append(("remove", aliases, version))
                for v in aip.versions:
                    if v.version_id == version:
                        v.version_aliases = [a for a in v.version_aliases if a not in aliases]

            def add_version_aliases(self, aliases, version):
                aip.calls.append(("add", aliases, version))
                for v in aip.versions:
                    if v.version_id == version:
                        v.version_aliases += aliases

        self.Model = Model
        self.models = SimpleNamespace(ModelRegistry=ModelRegistry)


def run_folder(tmp_path, run_id, recall):
    uri = str(tmp_path / "runs" / run_id)
    storage.write_json(f"{uri}/run.json", {"run_id": run_id, "kind": "tfidf", "snapshot": "s1",
                                           "environment": {"code_version": "abc1234"}})
    storage.write_json(f"{uri}/metrics_val.json", {"run_id": run_id, "kind": "tfidf", "weeks": ["20261005"],
                                                   "student": {"recall": recall, "budget": config.BUDGET},
                                                   "jev": {"recall": 0.97}})
    storage.write_json(f"{uri}/bundle/metadata.json", {"threshold": 0.5})
    storage.write_bytes(f"{uri}/bundle/model.joblib", b"model")
    return uri


def test_vertex_wrapper_registers_versions_and_moves_the_alias(tmp_path, monkeypatch):
    aip = FakeAiplatform()
    monkeypatch.setattr(registry.Vertex, "_aiplatform", lambda self: aip)
    monkeypatch.setattr(config, "registry_uri", lambda: str(tmp_path / "registry"))
    v = registry.Vertex("proj", "us-central1")
    assert v.model_name == "projects/proj/locations/us-central1/models/jev-student"
    assert not v.exists() and v.find("a") is None and registry.champion(v) is None
    first = registry.register(run_folder(tmp_path, "Run.A", 0.93), "img:1", v)
    assert first["registered"] and first["version"] == "1"
    upload = aip.calls[0][1]
    assert upload["model_id"] == "jev-student" and upload["parent_model"] is None
    assert upload["labels"]["run_id"] == "run-a" and upload["serving_container_predict_route"] == registry.PREDICT_ROUTE
    second = registry.register(run_folder(tmp_path, "b", 0.95), "img:2", v)
    assert second["previous"] == "1" and aip.calls[-2:] == [("remove", ["champion"], "1"), ("add", ["champion"], "2")]
    assert aip.calls[-3][1]["parent_model"] == v.model_name and aip.calls[-3][1]["model_id"] is None
    c = registry.champion(v)
    assert c["run_id"] == "b" and c["version"] == "2" and c["resource"] == "m@2"
    assert registry.register(str(tmp_path / "runs" / "b"), "img:2", v)["reason"] == "already the champion"
    d = registry.decide(run_folder(tmp_path, "c", 0.94), v)
    assert not d["passed"] and d["champion"] == {"version": "2", "run_id": "b", "recall": 0.95}


def test_gate_refuses_other_budgets_and_other_weeks():
    m = {"student": {"recall": 0.95, "budget": 0.2}, "weeks": ["w1"]}
    assert registry.gate(m, None) == (False, f"metrics are at budget 0.2, the gate reads {config.BUDGET}")
    m["student"]["budget"] = config.BUDGET
    ok, why = registry.gate(m, {"weeks": ["w2"], "recall": 0.9, "version": "1", "run_id": "r"})
    assert not ok and "not comparable" in why
    assert registry.label("Run ID/With Spaces") == "run-id-with-spaces" and len(registry.label("x" * 99)) == 63
    assert "vocab.txt" in registry.bundle_files("minilm")


# ---- job submission --------------------------------------------------------------------------------------------------------

def test_commit_refuses_uncommitted_image_files(monkeypatch):
    out = {"status": " M src/x.py", "log": "0123456789abcdef"}
    monkeypatch.setattr(vertex, "git", lambda *a: out["status"] if a[0] == "status" else out["log"])
    with pytest.raises(SystemExit, match="uncommitted"):
        vertex.commit()
    out["status"] = ""
    assert vertex.commit() == "0123456"


def test_image_exists_asks_artifact_registry(monkeypatch):
    seen = []
    monkeypatch.setattr(vertex.subprocess, "run", lambda cmd, **kw: seen.append(cmd) or SimpleNamespace(returncode=1))
    assert not vertex.image_exists("repo/img:tag") and seen[0][:5] == ["gcloud", "artifacts", "docker", "images", "describe"]


def fake_aiplatform_sdk(monkeypatch):
    jobs = []

    class CustomJob:
        def __init__(self, **kw):
            self.kw, self.resource_name, self.ran = kw, f"projects/p/customJobs/{len(jobs) + 1}", None
            jobs.append(self)

        def run(self, **kw):
            self.ran = ("run", kw)

        def submit(self, **kw):
            self.ran = ("submit", kw)

    aip = ModuleType("google.cloud.aiplatform")
    aip.init = lambda **kw: None
    aip.CustomJob = CustomJob
    types = ModuleType("google.cloud.aiplatform_v1.types")
    types.custom_job = SimpleNamespace(Scheduling=SimpleNamespace(Strategy=SimpleNamespace(SPOT="SPOT")))
    monkeypatch.setitem(sys.modules, "google.cloud.aiplatform", aip)
    monkeypatch.setitem(sys.modules, "google.cloud.aiplatform_v1", ModuleType("google.cloud.aiplatform_v1"))
    monkeypatch.setitem(sys.modules, "google.cloud.aiplatform_v1.types", types)
    return jobs


def test_submit_sends_a_spot_job_only_with_a_pushed_image(monkeypatch, capsys):
    jobs = fake_aiplatform_sdk(monkeypatch)
    monkeypatch.setattr(vertex, "commit", lambda: "abc1234")
    monkeypatch.setattr(vertex, "image_exists", lambda uri: True)
    s = vertex.submit("minilm", {"epochs": 1}, plan_only=False)
    assert json.loads(capsys.readouterr().out.split("\n", 1)[1])["submitted"] == s["display_name"]
    kind, kw = jobs[0].ran
    assert kind == "submit" and kw["scheduling_strategy"] == "SPOT" and kw["timeout"] == 7200
    assert kw["restart_job_on_worker_restart"] and jobs[0].kw["base_output_dir"].endswith("/vertex")
    vertex.submit("tfidf", plan_only=False, wait=True)
    kind, kw = jobs[1].ran
    assert kind == "run" and kw["sync"] and "scheduling_strategy" not in kw


# ---- the CLI ----------------------------------------------------------------------------------------------------------------

def test_cli_routes_every_command(monkeypatch, capsys):
    from trade_risk_training import train
    calls = []
    monkeypatch.setattr(train, "train", lambda *a: calls.append(("train", a)) or "runs/x")
    monkeypatch.setattr(train, "evaluate", lambda uri, split="val": calls.append(("evaluate", uri, split)) or {"r": 1})
    monkeypatch.setattr(train, "summary_line", lambda res: "summary")
    monkeypatch.setattr(vertex, "submit", lambda *a, **kw: calls.append(("submit", a, kw)))
    monkeypatch.setattr(registry, "register", lambda run, image: {"registered": True, "run": run, "image": image})
    monkeypatch.setattr(registry, "champion", lambda: None)
    monkeypatch.setattr(predict, "predict", lambda *a: {"args": list(a)})

    cli.main(["train", "--model", "tfidf", "--param", "min_df=2", "name=plain", "--evaluate"])
    assert calls == [("train", ("tfidf", None, None, None, {"min_df": 2, "name": "plain"})), ("evaluate", "runs/x", "val")]
    cli.main(["evaluate", "--run", "runs/y", "--split", "test"])
    assert calls[-1] == ("evaluate", "runs/y", "test")
    cli.main(["submit", "--model", "minilm", "--plan", "--no-evaluate"])
    assert calls[-1] == ("submit", ("minilm", {}), {"plan_only": True, "wait": False, "evaluate": False})
    cli.main(["register", "--run", "r", "--serving-image", "img"])
    cli.main(["champion"])
    cli.main(["predict", "--run", "r", "--snapshot", "s", "--out", "p.parquet"])
    out = capsys.readouterr().out
    assert '"image": "img"' in out and "no champion yet" in out and '"test"' in out and "summary" in out
    with pytest.raises(SystemExit):
        cli.main(["submit", "--model", "minilm"])              # --plan or --yes is required
