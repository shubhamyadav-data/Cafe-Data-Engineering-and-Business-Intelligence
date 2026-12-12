import argparse
import json
import logging
from datetime import datetime
from uuid import uuid4

import psycopg

from src.config import ETLConfig
from src.extract.sqlite_source import extract_snapshot
from src.load.warehouse import load_snapshot
from src.transform.sales import transform_snapshot
from src.validate.quality import validate_source


logger = logging.getLogger("roddy.etl")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Extract and validate Roddy Coffee POS data."
    )
    parser.add_argument(
        "--load",
        action="store_true",
        help="write transformed records to Supabase (not the default)",
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(message)s",
    )
    run_id = uuid4()
    started_at = datetime.now()

    source_path = ETLConfig.from_env().sqlite_source_path
    snapshot = extract_snapshot(source_path)
    result = transform_snapshot(snapshot)
    quality = validate_source(snapshot, result)

    report = {
        "run_id": str(run_id),
        "mode": "load" if args.load else "dry-run",
        "source_counts": result.source_counts,
        "transformed_counts": result.transformed_counts,
        "rejected_counts": result.reject_counts,
        "rejected_total": len(result.rejects),
        "demo_orders_flagged": sum(order["is_demo"] for order in result.orders),
        "quality_status": quality["overall_status"],
        "quality_check_counts": {
            status: sum(check["status"] == status for check in quality["checks"])
            for status in ("PASS", "WARN", "FAIL", "INFO")
        },
    }
    print(json.dumps(report, indent=2, sort_keys=True))

    if args.load:
        try:
            load_snapshot(result, run_id, started_at)
        except psycopg.Error as error:
            logger.error(
                "Warehouse operation failed (%s); sensitive connection details omitted.",
                type(error).__name__,
            )
            raise SystemExit(1) from None
    else:
        logger.info("Dry run complete; no Supabase connection or writes were made.")

    if result.rejects:
        logger.warning(
            "Validation rejected %d source records; see reject counts above.",
            len(result.rejects),
        )


if __name__ == "__main__":
    main()
