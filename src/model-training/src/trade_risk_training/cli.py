"""student: train, evaluate, register and submit the Jev student (README.md).

    uv run student train --model tfidf                  # train on this machine; the run goes to gs://trade-risk-ml/runs
    uv run student evaluate --run gs://.../runs/<id>    # numbers on the validation week -> metrics_val.json, W&B
    uv run student submit --model minilm --plan         # a Vertex AI job: machine, Spot, cost; nothing submitted
    uv run student submit --model minilm --yes          # submit it (after the plan has been agreed)
    uv run student champion                             # the Model Registry's champion: version, run, recall
    uv run student predict --run <uri> --snapshot <uri> --split test --out p.parquet   # score a split, as serving does
    uv run student register --run gs://.../runs/<id> --serving-image <student API image>   # past the gate only

The same module is the entry point of the Vertex AI jobs (python -m trade_risk_training.cli train ...).
"""

import argparse
import json
import logging


def _params(pairs) -> dict:
    out = {}
    for p in pairs or []:
        k, _, v = p.partition("=")
        try:
            out[k] = json.loads(v)
        except json.JSONDecodeError:
            out[k] = v
    return out


def cmd_train(a) -> None:
    from trade_risk_training import train
    uri = train.train(a.model, a.snapshot, a.out, a.run_id, _params(a.param))
    if a.evaluate:
        print(train.summary_line(train.evaluate(uri)))


def cmd_evaluate(a) -> None:
    from trade_risk_training import train
    res = train.evaluate(a.run, a.split)
    print(json.dumps(res, indent=1))
    print(train.summary_line(res))


def cmd_submit(a) -> None:
    from trade_risk_training import vertex
    vertex.submit(a.model, _params(a.param), plan_only=not a.yes, wait=a.wait, evaluate=not a.no_evaluate)


def cmd_register(a) -> None:
    from trade_risk_training import registry
    print(json.dumps(registry.register(a.run, a.serving_image), indent=1))


def cmd_predict(a) -> None:
    from trade_risk_training import predict
    print(json.dumps(predict.predict(a.run, a.snapshot, a.split, a.out), indent=1))


def cmd_champion(a) -> None:
    from trade_risk_training import registry
    c = registry.champion()
    print(json.dumps(c, indent=1) if c else f"no {registry.ALIAS} yet: nothing registered in {registry.MODEL_ID}")


def main(argv=None) -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    for noisy in ("httpx", "urllib3", "google.auth", "filelock", "huggingface_hub"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    p = argparse.ArgumentParser(description="The Jev student: a small model that imitates layer 2.")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("train", help="train one student and write its run")
    s.add_argument("--model", choices=("tfidf", "minilm"), required=True)
    s.add_argument("--snapshot", help="snapshot uri (default: gs://<bucket>/snapshots/<STUDENT_SNAPSHOT>)")
    s.add_argument("--out", help="where runs go (default: gs://<bucket>/runs)")
    s.add_argument("--run-id", help="default: <model>-<UTC time>-<random>")
    s.add_argument("--param", nargs="*", help="model parameters, key=value (value as JSON when it parses)")
    s.add_argument("--evaluate", action="store_true", help="evaluate on the validation week afterwards")
    s.set_defaults(fn=cmd_train)
    s = sub.add_parser("evaluate", help="a run's numbers on its snapshot's validation week")
    s.add_argument("--run", required=True, help="the run's uri")
    s.add_argument("--split", default="val")
    s.set_defaults(fn=cmd_evaluate)
    s = sub.add_parser("submit", help="train (and evaluate) on Vertex AI; --plan shows the job and its cost")
    s.add_argument("--model", choices=("tfidf", "minilm"), required=True)
    s.add_argument("--param", nargs="*")
    g = s.add_mutually_exclusive_group(required=True)
    g.add_argument("--plan", action="store_true", help="print the job and its cost; submit nothing")
    g.add_argument("--yes", action="store_true", help="submit (only after the plan has been agreed)")
    s.add_argument("--wait", action="store_true", help="wait for the job to finish")
    s.add_argument("--no-evaluate", action="store_true", help="the job only trains")
    s.set_defaults(fn=cmd_submit)
    s = sub.add_parser("register", help="a run as the new champion in the Model Registry, if it passes the gate")
    s.add_argument("--run", required=True)
    s.add_argument("--serving-image", required=True, help="the student API image every version names (src/model-deploy)")
    s.set_defaults(fn=cmd_register)
    s = sub.add_parser("champion", help="the version serving deploys, with its numbers")
    s.set_defaults(fn=cmd_champion)
    s = sub.add_parser("predict", help="score one split of a snapshot with a run's bundle, the way serving does")
    s.add_argument("--run", required=True, help="the run's uri")
    s.add_argument("--snapshot", required=True, help="the snapshot's uri or folder")
    s.add_argument("--split", default="test")
    s.add_argument("--out", required=True, help="a local parquet file (never replaced)")
    s.set_defaults(fn=cmd_predict)
    a = p.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
