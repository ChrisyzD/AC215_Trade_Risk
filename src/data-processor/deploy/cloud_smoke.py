"""Cloud smoke run of the processor: one whole UTC day, staged on the container's local disk, outputs create-only.

    reads   gs://<bucket>/<input prefix><ts>.parquet          the collector's clean batches (never written)
    writes  gs://<bucket>/<out>/processed/layer1/<day>/...      the processor's unchanged run layout (runs/<run_id>/,
                                                                CURRENT.json), copied after the processor finishes
            gs://<bucket>/<out>/provenance.json                 inputs (generation, md5, size), outputs, image, exit code

<out> = <output prefix><execution id>/, so every execution has its own prefix and every write is create-only
(if_generation_match=0): nothing that exists is ever replaced. The output prefix may not start with a production
prefix (clean/, raw/, processed/, ops/). The processor runs on local disk because runs.py relies on os.replace being
atomic, which a GCS FUSE mount does not give.

A bucket written as file:///some/dir is a local folder, so the script can be tested offline.
"""

import argparse
import base64
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

PROTECTED = ("clean/", "raw/", "processed/", "ops/")


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Local:
    def __init__(self, root: str):
        self.root, self.uri = Path(root), f"file://{root}"

    def get(self, key: str, dest: Path) -> dict:
        src = self.root / key
        if not src.exists():
            raise FileNotFoundError(key)
        shutil.copyfile(src, dest)
        return {"generation": None, "md5": _md5(dest), "size": dest.stat().st_size}

    def put(self, key: str, src: Path) -> dict:
        dest = self.root / key
        if dest.exists():
            raise FileExistsError(key)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dest)
        return {"generation": None, "md5": _md5(src), "size": src.stat().st_size}


class GCS:
    def __init__(self, bucket: str):
        from google.cloud import storage
        self.bucket, self.uri = storage.Client().bucket(bucket), f"gs://{bucket}"

    def get(self, key: str, dest: Path) -> dict:
        blob = self.bucket.get_blob(key)
        if blob is None:
            raise FileNotFoundError(key)
        # Pin the generation listed, so the file read is the one recorded
        blob.download_to_filename(str(dest), if_generation_match=blob.generation, checksum="md5")
        return {"generation": blob.generation, "md5": blob.md5_hash, "size": blob.size}

    def put(self, key: str, src: Path) -> dict:
        blob = self.bucket.blob(key)
        blob.upload_from_filename(str(src), if_generation_match=0, checksum="md5")   # create-only
        return {"generation": blob.generation, "md5": blob.md5_hash, "size": blob.size}


def _md5(p: Path) -> str:
    return base64.b64encode(hashlib.md5(p.read_bytes()).digest()).decode()


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("day", nargs="?", default=os.environ.get("SMOKE_DAY"),
                   help="YYYYMMDD (default $SMOKE_DAY), a Monday: layer 1 needs the week's batches from Monday to the day")
    p.add_argument("--bucket", default=os.environ.get("SMOKE_BUCKET", "trade-risk-data"))
    p.add_argument("--input-prefix", default="clean/gkg/")
    p.add_argument("--output-prefix", default="pilot/ms3-smoke/")
    p.add_argument("--layer2-plan", action="store_true", help="also print layer 2's Jev plan (calls nothing)")
    a = p.parse_args()
    a.layer2_plan = a.layer2_plan or os.environ.get("SMOKE_LAYER2_PLAN") == "1"
    if not (a.day and len(a.day) == 8 and a.day.isdigit()):
        raise SystemExit("give the day as YYYYMMDD (argument or SMOKE_DAY)")

    out_prefix = a.output_prefix.rstrip("/") + "/"
    if out_prefix == "/" or out_prefix.startswith(PROTECTED):
        raise SystemExit(f"output prefix {a.output_prefix!r} overlaps production data")
    execution = os.environ.get("CLOUD_RUN_EXECUTION") or f"local-{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}"
    out = f"{out_prefix}{execution}/"
    store = Local(a.bucket[len("file://"):]) if a.bucket.startswith("file://") else GCS(a.bucket)

    data = Path(os.environ.get("PROCESSOR_DATA_DIR", "/data"))
    if data.exists() and any(data.iterdir()):
        raise SystemExit(f"{data} is not empty; the smoke run starts from nothing")
    clean = data / "clean" / "gkg"
    clean.mkdir(parents=True)

    from trade_risk_processor import steps   # after PROCESSOR_DATA_DIR is final
    record = {"execution": execution, "day": a.day, "started_at": now(), "bucket": store.uri,
              "image_code_version": os.environ.get("CODE_VERSION"), "job": os.environ.get("CLOUD_RUN_JOB"),
              "task_index": os.environ.get("CLOUD_RUN_TASK_INDEX"), "inputs": [], "missing": [], "steps": [],
              "outputs": []}

    t0 = time.time()
    for ts in steps.day_batches(a.day):
        key = f"{a.input_prefix}{ts}.parquet"
        try:
            record["inputs"].append({"key": key, **store.get(key, clean / f"{ts}.parquet")})
        except FileNotFoundError:
            record["missing"].append(key)
    record["download_s"] = round(time.time() - t0, 1)
    print(f"inputs: {len(record['inputs'])} batches, missing {len(record['missing'])}, "
          f"{record['download_s']} s", flush=True)

    commands = [["processor", "layer1", f"{a.day}000000", f"{a.day}234500"]]
    if a.layer2_plan:
        commands.append(["processor", "layer2", f"{a.day}000000", f"{a.day}234500", "--plan"])
    code = 0
    for cmd in commands:
        t0 = time.time()
        r = subprocess.run(cmd, capture_output=True, text=True)
        sys.stderr.write(r.stderr[-4000:])
        print(r.stdout, flush=True)
        step = {"cmd": " ".join(cmd), "exit_code": r.returncode, "seconds": round(time.time() - t0, 1)}
        try:
            step["result"] = json.loads(r.stdout)
        except json.JSONDecodeError:
            step["stdout_tail"] = r.stdout[-2000:]
        record["steps"].append(step)
        if r.returncode:
            code = r.returncode
            break

    # Copy what the processor wrote (never the inputs), run files before CURRENT.json, all create-only
    processed = data / "processed"
    files = sorted(processed.rglob("*")) if processed.exists() else []
    files = [f for f in files if f.is_file()]
    files.sort(key=lambda f: f.name == "CURRENT.json")
    for f in files:
        key = f"{out}{f.relative_to(data).as_posix()}"
        record["outputs"].append({"key": key, **store.put(key, f)})

    record["finished_at"], record["exit_code"] = now(), code
    prov = data / "provenance.json"
    prov.write_text(json.dumps(record, indent=2, default=str))
    store.put(f"{out}provenance.json", prov)
    print(f"provenance: {store.uri}/{out}provenance.json ({len(record['outputs'])} outputs, exit {code})")
    return code


if __name__ == "__main__":
    sys.exit(main())
