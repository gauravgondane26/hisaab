"""`python -m eval.runner run --config eval/configs/cheap-only.yaml` | `report --run-id N`.

Runs where Tesseract is installed: `make eval CONFIG=...` uses the `eval` compose service.
"""

import argparse
import logging
import os

from sqlalchemy.orm import Session

from eval.runner.config import EvalConfig
from eval.runner.report import report
from eval.runner.run import run_eval
from hisaab_api.db import get_engine
from hisaab_api.storage import get_store
from hisaab_worker.jobs import get_llm_client, get_ocr_engine


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m eval.runner")
    sub = parser.add_subparsers(dest="command", required=True)
    run_p = sub.add_parser("run", help="replay a dataset under a config and record the run")
    run_p.add_argument("--config", required=True)
    run_p.add_argument(
        "--dataset",
        help="run the config on this dataset instead of its own (`corrections`: reviewed uploads)",
    )
    report_p = sub.add_parser("report", help="print a run's summary as markdown")
    report_p.add_argument("--run-id", type=int, required=True)
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)  # one line per API call is noise
    with Session(get_engine()) as session:
        if args.command == "run":
            run = run_eval(
                EvalConfig.load(args.config, args.dataset),
                session,
                get_store(),
                get_ocr_engine(),
                get_llm_client(),
                git_sha=os.environ.get("GIT_SHA", "unknown"),
            )
            print(report(session, run.id))
        else:
            print(report(session, args.run_id))


if __name__ == "__main__":
    main()
