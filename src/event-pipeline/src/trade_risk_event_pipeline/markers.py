"""Reading the completion markers the other stages leave on disk. Pure reads of small JSON files."""

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path


def read_json(path: Path):
    """The parsed file, None if absent, and a ValueError if present but not valid JSON."""
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as e:
        raise ValueError(f"{path}: {e}") from e


def parse_time(s: str) -> datetime:
    t = datetime.fromisoformat(s)
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def latest(data_dir: Path):
    """live/LATEST.json: the live processor's commit marker, written last in a run."""
    return read_json(Path(data_dir) / "live" / "LATEST.json")


def l3_current(data_dir: Path, day: str) -> str | None:
    """The run id layer 3 currently selects for the day, or None."""
    c = read_json(Path(data_dir) / "processed" / "layer3" / day / "CURRENT.json")
    return c["run_id"] if c else None


def pointer(data_dir: Path):
    """grouping/CURRENT.json: what the last publication consumed. The pipeline's watermark."""
    try:
        return read_json(Path(data_dir) / "grouping" / "CURRENT.json")
    except ValueError:
        return None                      # a damaged pointer is treated as no publication: the next one replaces it


def previous_day(day: str) -> str:
    return (datetime.strptime(day, "%Y%m%d") - timedelta(days=1)).strftime("%Y%m%d")


def has_extraction(data_dir: Path, day: str) -> bool:
    return (Path(data_dir) / "events" / "l3_event" / day / "event_mentions" / "CURRENT.json").is_file()


def ledger_total(path: Path) -> float:
    """What the extractor's spend ledger holds (the sum of every row's usd), the way llm.Spend.total() reads it."""
    p = Path(path)
    if not p.exists():
        return 0.0
    total = 0.0
    for line in p.read_text().splitlines():
        if line.strip():
            try:
                total += float(json.loads(line)["usd"])
            except (ValueError, KeyError, TypeError):
                continue                 # a torn last line does not stop the accounting
    return round(total, 6)
