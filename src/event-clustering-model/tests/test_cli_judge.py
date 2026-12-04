import json

import numpy as np
import pandas as pd
import pytest

from trade_risk_event_clustering import judge, prompts_v2
from trade_risk_event_clustering_model import prompts_v1
from trade_risk_event_clustering_model import cli, io


@pytest.fixture
def data(tmp_path):
    root, n = tmp_path / "events" / "identity_v2", 12
    ids = [f"a{i:02d}:m00" for i in range(n)]
    D = pd.DataFrame({"mention_id": ids, "article_id": [f"a{i:02d}" for i in range(n)], "mention_index": 0,
                      "crawl_time": [f"2026-10-{i + 1:02d}T00:00:00Z" for i in range(n)], "day": "20261026", "in_s1": False,
                      "title": "t", "partition": "validation", "source_name": "s", "page_date": None,
                      "description": [f"group{i % 3} report {i}" for i in range(n)], "modality": "actual", "is_primary": True,
                      "event_date": None, "effective_date": None, "gkg_record_id": "g", "chunk_ids": [["chunk0"]] * n,
                      "extraction": "fixture"})
    rid = io.publish(root / "mentions", {"mentions.parquet": D}, {"extractions": {"fixture": {"run_id": "extract0"}}}).name
    io.publish(root / "passages", {"passages.parquet": pd.DataFrame({"mention_id": ids, "passages": [["p"]] * n})}, {"mentions_run": rid})
    A = pd.DataFrame({"mention_id": ids, "reference_event_id": [f"e{i % 3}" for i in range(n)], "validity": "valid",
                      "status": "agreed", "partition": "validation"})
    io.publish(tmp_path / "ref" / "published_validation", {"assignments.parquet": A},
               {"reference_version": "v", "guideline": {"version": "1.2"}})
    X = np.eye(3)[[i % 3 for i in range(n)]]
    np.savez(tmp_path / "v.npz", ids=np.array(ids), vectors=X)
    return tmp_path


def fake(m, system, user, schema):
    if "assignments" in schema["properties"]:
        reg, batch = user.split("BATCH")
        key = {}
        for b in reg.split("\nE")[1:]:
            key[b.split("group")[1][0]] = "E" + b.split(" ")[0]
        rows = [(x.split(" |")[0], y.split("group")[1][0]) for x, y in zip(batch.strip().split("\n")[::3], batch.strip().split("\n")[1::3])]
        return {"text": json.dumps({"assignments": [{"mention_id": i, "cluster": key.get(g, f"NEW{g}")} for i, g in rows]}),
                "input_tokens": 10, "output_tokens": 5, "model_version": "f"}
    new = user.split("CANDIDATE")[0].split("group")[1][0]
    labs = [x.split(":")[0] for x in user.split("CANDIDATE events:\n")[1].split("\n") if x.startswith("C") and x.endswith(":")]
    parts = user.split("CANDIDATE events:\n")[1]
    return {"text": json.dumps({"decisions": [{"candidate": c, "reason": "r", "relation": "SAME_EVENT" if f"group{new}" in parts.split(
        f"{c}:\n")[1].split("\nC")[0] else "RELATED_EVENT"} for c in labs]}), "input_tokens": 10, "output_tokens": 5, "model_version": "f"}


CONF = {"bge": {"algorithm": "average", "threshold": 0.5, "same_article": False}, "llm": {"batch": 5},
        "bge_hybrid": {"k": 10, "accept_hi": 2.0, "reject_lo": -1.0, "max_clusters": 5, "members_shown": 2, "same_article": False}}


@pytest.mark.parametrize("method", list(CONF))
def test_cluster_then_evaluate_end_to_end(data, method, monkeypatch):
    monkeypatch.setattr(cli, "vertex", lambda p: fake)
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "p")
    (data / "c.json").write_text(json.dumps(CONF[method]))
    base = ["--data", str(data)]
    args = ["cluster", "--method", method, "--partition", "validation", "--config", str(data / "c.json"), "--out", str(data / "out"),
            "--cache", str(data / "cache"), "--budget", "5"] + (["--vectors", str(data / "v.npz")] if method != "llm" else [])
    cli.main(base + args + ["--live"])
    ev = ["evaluate", "--run", str(data / "out"), "--partition", "validation", "--reference", str(data / "ref")]
    cli.main(base + ev)
    f = next((data / "out").glob("eval.*.json"))
    r = json.loads(f.read_text())
    assert r["primary"]["b3_f1"] == 1 and r["population"] == 12 and r["method"] == method
    cli.main(base + args)                                    # replay without a client: same partition from the cache
    _, m = io.current(data / "out")
    assert m["clusters"] == 3 and m["judge"].get("calls", 0) == 0


def test_evaluate_refuses_another_population(data, monkeypatch):
    (data / "c.json").write_text(json.dumps(CONF["bge"]))
    cli.main(["--data", str(data), "cluster", "--method", "bge", "--partition", "validation", "--config", str(data / "c.json"),
              "--vectors", str(data / "v.npz"), "--out", str(data / "out")])
    run, m = io.current(data / "out")
    D = pd.read_parquet(run / "assignments.parquet")
    io.publish(data / "bad", {"assignments.parquet": D.iloc[1:]}, {k: m[k] for k in ("method", "partition", "mention_ids_sha256")})
    with pytest.raises(Exception, match="missing"):
        cli.main(["--data", str(data), "evaluate", "--run", str(data / "bad"), "--partition", "validation", "--reference", str(data / "ref")])


def test_app_export_preserves_all_event_memberships(data):
    (data / "c.json").write_text(json.dumps(CONF["bge"]))
    args = ["--data", str(data)]
    cli.main(args + ["cluster", "--method", "bge", "--partition", "validation", "--config", str(data / "c.json"),
                     "--vectors", str(data / "v.npz"), "--out", str(data / "run")])
    cli.main(args + ["export-app", "--run", str(data / "run"), "--out", str(data / "app")])
    rows = [json.loads(line) for line in (data / "app" / "20261026.jsonl").read_text().splitlines()]
    assert len({r["model_mention_id"] for r in rows}) == 12
    assert len({r["event_key"] for r in rows if r["story_id"] == "g"}) == 3
    assert rows[0]["supporting_chunk_ids"] == ["chunk0"] and rows[0]["extraction_run_id"] == "extract0"


def test_judge_budget_cache_and_retries(tmp_path):
    n = [0]

    class Busy(Exception):
        code = 429

    def flaky(m, s, u, sc):
        n[0] += 1
        if n[0] == 1:
            raise Busy
        return {"text": "not json" if u == "bad" else '{"a": 1}', "input_tokens": 1, "output_tokens": 1, "model_version": "x"}
    j = judge.Judge(tmp_path, 1.0, flaky, sleep=lambda s: None)
    assert j.ask("s", "u", {}) == {"a": 1} and j.ask("s", "u", {}) == {"a": 1} and n[0] == 2 and j.ask("s", "bad", {}) is None
    with pytest.raises(judge.CacheMiss):
        judge.Judge(tmp_path).ask("s", "new", {})
    assert judge.Judge(tmp_path).ask("s", "u", {}) == {"a": 1}
    with pytest.raises(judge.BudgetStop):
        judge.Judge(tmp_path / "y", 0.0, flaky).ask("s", "u", {})
    assert judge.Judge(tmp_path, model={"seed": 1}).key("s", "u", {}) != j.key("s", "u", {})


def test_historical_prompts_are_unchanged():
    import hashlib
    h = lambda v, s: hashlib.sha256((v + s).encode()).hexdigest()  # noqa: E731
    assert h(prompts_v1.HYBRID_VERSION, prompts_v1.HYBRID_SYSTEM) == "99afb3f1021769f968ea289d03960680228846a40a5c0ba29e69777d4ea2b14f"
    assert h(prompts_v1.LLM_VERSION, prompts_v1.LLM_SYSTEM) == "e14e8b871e76288c1e21bbd2064c1e5e9227c1205d7f042040a2cecb17f286a7"
    assert "same article_id" not in prompts_v2.RULES and prompts_v2.RULES in prompts_v2.LLM_SYSTEM
