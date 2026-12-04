# Reuse the Extractor service for cache-only integration preparation. No inference/training environment is shared.
FROM trade-risk/event-extractor:local
COPY src/event-clustering/experiments/production_smoke/replay_day.py /integration/replay_day.py
COPY src/event-clustering/experiments/production_smoke/check_frozen.py /integration/check_frozen.py
ENTRYPOINT ["python", "/integration/replay_day.py"]
