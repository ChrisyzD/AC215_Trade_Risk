"""API v2: the measure-centred product (Monday brief, measure page, alerts, explore, track record).

It serves the forecaster's app export (``forecaster export-app``): US AD/CVD cases from the measure registry,
each Monday's out-of-fold forecast from two hazard models, and the official record dated by when it became known.
Every read is point in time: ``as_of`` hides every record, forecast and outcome that was not known by the end of
that day. Profiles are not stored; the client sends its profile with each request.
"""

from trade_risk_api.v2.routes import router

__all__ = ["router"]
