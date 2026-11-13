"""Write a tiny, untrained MiniLM-shaped bundle for the serving API's tests (src/model-deploy/tests/fixtures).

    uv run --group gpu python scripts/make_tiny_bundle.py ../model-deploy/tests/fixtures/tiny_bundle

The bundle goes through the same save() as a real student (ONNX export, tokenizer, check.json), so the API's tests
exercise the real loading and self-check path; its weights are random and it is a few hundred kB.
"""

import json
import sys
from pathlib import Path

import torch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from test_transformer import tiny_student  # noqa: E402

from trade_risk_training import config, text  # noqa: E402

out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)
torch.manual_seed(0)
m = tiny_student(out)
(out / "vocab.txt").unlink()                     # save_pretrained writes its own copy
m.save(out)
meta = {"run_id": "tiny-test", "kind": "minilm", "text_version": text.TEXT_VERSION, "categories": list(config.CATEGORIES),
        "score": "mean(1 - p_none, trade_effect)", "threshold": 0.5, "budget": config.BUDGET,
        "threshold_from": "a fixed value (test bundle)", "snapshot": "none", "code_version": "test"}
(out / "metadata.json").write_text(json.dumps(meta, indent=1) + "\n")
print(sorted(p.name for p in out.iterdir()))
