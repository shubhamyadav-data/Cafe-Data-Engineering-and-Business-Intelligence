import json
from datetime import datetime
from pathlib import Path

import psycopg

from src.config import ETLConfig
from src.extract.sqlite_source import extract_snapshot
from src.transform.sales import transform_snapshot
from src.validate.quality import validate_source
from src.validate.report import render_data_quality_report
from src.validate.warehouse import compare_source_to_warehouse, inspect_warehouse


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
REPORT_PATH = REPOSITORY_ROOT / "docs" / "validation" / "phase5_data_quality_report.md"


def main() -> None:
    source_path = ETLConfig.from_env().sqlite_source_path
    snapshot = extract_snapshot(source_path)
    transformed = transform_snapshot(snapshot)
    source_quality = validate_source(snapshot, transformed)
    try:
        warehouse = inspect_warehouse()
    except psycopg.Error as error:
        raise SystemExit(
            f"Read-only warehouse inspection failed ({type(error).__name__}); "
            "connection details omitted."
        ) from None
    warehouse_quality = compare_source_to_warehouse(
        snapshot,
        transformed,
        warehouse,
    )

    report = render_data_quality_report(
        source_quality,
        warehouse_quality,
        warehouse,
        source_path,
        datetime.now(),
    )
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(report, encoding="utf-8")
    print(
        json.dumps(
            {
                "report_path": str(REPORT_PATH),
                "source_quality_status": source_quality["overall_status"],
                "warehouse_status": warehouse_quality["status"],
                "source_counts": source_quality["source_counts"],
                "transformed_counts": source_quality["transformed_counts"],
                "rejected_total": source_quality["rejected_total"],
                "warehouse_table_counts": warehouse.table_counts,
                "incremental_status": warehouse_quality["incremental"]["status"],
            },
            indent=2,
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
