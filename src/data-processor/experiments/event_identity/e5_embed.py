# E5 embeddings of the frozen mentions (non-BGE candidate signal); run in the rag-baseline image
import sys, json, hashlib, numpy as np, pandas as pd
from sentence_transformers import SentenceTransformer
mdir, out = sys.argv[1:3]
D = pd.read_parquet(mdir + "/mentions.parquet")
m = SentenceTransformer("intfloat/e5-base-v2", device="cpu")
v = m.encode(["query: " + d + " | " + t for d, t in zip(D.description, D.title)], normalize_embeddings=True, batch_size=32)
np.savez(out, ids=np.array(D.mention_id.tolist()), vectors=v.astype("float32"))
import sentence_transformers as st
json.dump({"model": "intfloat/e5-base-v2", "commit": getattr(m[0].auto_model.config, "_commit_hash", None), "rows": len(D), "dim": int(v.shape[1]), "sentence_transformers": st.__version__, "mentions_sha256": hashlib.sha256(open(mdir + "/mentions.parquet", "rb").read()).hexdigest()}, open(out.replace(".npz", ".json"), "w"), indent=1)
