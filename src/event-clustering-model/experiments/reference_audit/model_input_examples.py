"""Render, from real frozen Validation mentions, exactly what each method receives (read-only; no model call).

    uv run --no-sync python experiments/reference_audit/model_input_examples.py --data ../../data/dev > examples.md
"""
import argparse
import json
from pathlib import Path

from trade_risk_event_clustering import encoder, prompts_v2
from trade_risk_event_clustering_model import io
from trade_risk_event_clustering.methods import hybrid

ap = argparse.ArgumentParser()
ap.add_argument("--data", required=True)
a = ap.parse_args()
M, _ = io.mentions(Path(a.data) / "events" / "identity_v2", "validation")
by_art = {}
for m in M:
    by_art.setdefault(m["article_id"], []).append(m)
art = next(v for v in by_art.values() if len(v) == 2 and v[0]["description"] != v[1]["description"])     # one article, two mentions
q, other = art[1], art[0]
words = lambda m: set(m["description"].lower().split())  # noqa: E731
cand = max((m for m in M if m["article_id"] != q["article_id"]), key=lambda m: (len(words(q) & words(m)) / len(words(q) | words(m)), m["mention_id"]))
cfg = json.loads((Path(__file__).resolve().parents[1] / "validation_baselines" / "policy_validation_v1" / "configs" / "m1_llm_batch.json").read_text())
print(f"# Model inputs on real frozen Validation mentions\n\nMentions: `{q['mention_id']}` (query), `{other['mention_id']}` "
      f"(second mention of the same article), `{cand['mention_id']}` (another article).\n")
print("## bge and the embedding half of bge_hybrid: the encoded string (`desc` variant)\n")
print("```\n" + encoder.text(q, "desc") + "\n```\nOnly the description is encoded: no title, source, date, modality or evidence. "
      f"(Variant `desc_title` would be `{encoder.text(q, 'desc_title')[:60]}…`.)\n")
print("## bge_hybrid: LLM judgment input (only for mentions whose best earlier cosine is inside the band)\n")
print("System prompt:\n```\n" + prompts_v2.HYBRID_SYSTEM + "\n```\nUser prompt:\n```\n" + hybrid.render(q, [("C1", [cand, other])]) + "```\n")
print("## full_llm: one batch request (batch size " + str(cfg.get("parameters", cfg).get("batch", 40)) + ")\n")
print("System prompt:\n```\n" + prompts_v2.LLM_SYSTEM + "\n```\nUser prompt (registry of open events, then the batch):\n```\n"
      + prompts_v2.llm_user([q, other], [("E1", [cand])], []) + "```\n")
