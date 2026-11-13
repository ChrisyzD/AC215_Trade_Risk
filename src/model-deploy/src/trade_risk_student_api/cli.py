"""student-api: serve the bundle at STUDENT_MODEL_URI (or the one in STUDENT_MODEL_DIR) on PORT."""

import uvicorn

from trade_risk_student_api import config, logs


def main() -> None:
    logs.setup(config.LOG_LEVEL)
    from trade_risk_student_api.app import create_app
    uvicorn.run(create_app(), host=config.HOST, port=config.PORT, log_config=None, access_log=False)


if __name__ == "__main__":
    main()
