import sys

import psycopg

from src.database.postgres import apply_ddl, test_connection


def main() -> None:
    try:
        test_connection()
        print("PostgreSQL connectivity: successful.")
        apply_ddl()
    except psycopg.OperationalError as error:
        print(
            "PostgreSQL operation failed "
            f"({type(error).__name__}); connection details were omitted.",
            file=sys.stderr,
        )
        raise SystemExit(1) from None
    print("Analytics schema and additive migrations applied.")


if __name__ == "__main__":
    main()
