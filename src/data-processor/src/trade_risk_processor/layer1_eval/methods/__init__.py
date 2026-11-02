"""Layer-1 methods: one module per method. See experiments/layer1/README.md for the contract.

  NAME          unique id, same as the file name
  DESCRIPTION   one line
  COLUMNS       frame columns the method reads (only these are loaded)
  DERIVED_FROM  the weeks (YYYYMMDD) whose data or misses the rules were written from, or a learned method was trained
                on; () if none. New methods are written from the mining weeks (config.MINE_WEEKS) only. Results on
                these weeks count as in-sample. The sealed test week is not allowed.
  layer1(f)     f: frame with COLUMNS, indexed by row_id -> Series on the same index, bool (keep) or float (score,
                higher = keep first; NaN never passes)
  THRESHOLD     score methods only: keep when score >= THRESHOLD. Without it a score method gets curves but cannot be
                selected.
  SOURCES       optional: modules whose text is part of the method's fingerprint (shared rules it imports)
"""

import hashlib
import importlib
import inspect
import pkgutil
from types import ModuleType

from trade_risk_processor.layer1_eval import config, rules

REQUIRED = ("NAME", "DESCRIPTION", "COLUMNS", "DERIVED_FROM", "layer1")


def available() -> list[str]:
    return sorted(m.name for m in pkgutil.iter_modules(__path__))


def load(name: str) -> ModuleType:
    try:
        mod = importlib.import_module(f"{__name__}.{name}")
    except ModuleNotFoundError as e:
        raise SystemExit(f"no layer-1 method '{name}'. Available: {', '.join(available())}") from e
    missing = [k for k in REQUIRED if not hasattr(mod, k)]
    if missing:
        raise SystemExit(f"method '{name}' is missing {missing}")
    if mod.NAME != name:
        raise SystemExit(f"method file '{name}.py' has NAME = '{mod.NAME}'; make them the same")
    weeks = tuple(mod.DERIVED_FROM)
    if any(not (isinstance(w, str) and len(w) == 8 and w.isdigit()) for w in weeks):
        raise SystemExit(f"method '{name}': DERIVED_FROM must list weeks as 'YYYYMMDD' strings, got {weeks!r}")
    if config.TEST_WEEK in weeks:
        raise SystemExit(f"method '{name}' is derived from the sealed test week {config.TEST_WEEK}: not allowed")
    return mod


def fingerprint(mod: ModuleType) -> str:
    """Hash of the method's source plus rules.py (shared by the baselines) and any module the method lists in SOURCES
    (shared rule text, such as mine_rules); changes whenever any of them changes."""
    src = inspect.getsource(mod) + inspect.getsource(rules) + "".join(inspect.getsource(m) for m in getattr(mod, "SOURCES", ()))
    return hashlib.sha256(src.encode()).hexdigest()[:12]
