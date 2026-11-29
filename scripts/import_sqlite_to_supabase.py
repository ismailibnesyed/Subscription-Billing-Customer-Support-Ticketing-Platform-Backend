"""Copy local Subflow SQLite databases into separate PostgreSQL schemas.

The destination tables keep their normal relational columns and constraints.
Each source gets its own schema so reused IDs in the two SQLite files cannot
overwrite one another.

Run from the project root:
    python -m scripts.import_sqlite_to_supabase
    python -m scripts.import_sqlite_to_supabase --apply
"""
from __future__ import annotations

import argparse
import sqlite3
from pathlib import Path
from typing import Any

from sqlalchemy import MetaData, create_engine, select, text
from sqlalchemy.dialects.postgresql import insert

from app.core.config import settings
from app.core.database import Base, engine
import app.models  # noqa: F401  Register all application tables on Base.metadata.


DEFAULT_SOURCES = (Path("subflow.db"), Path("test_flow.db"))


def _source_schema(path: Path) -> str:
    """Map supported source filenames to safe PostgreSQL schema names."""
    name = path.stem.lower()
    if name not in {"subflow", "test_flow"}:
        raise ValueError(
            f"Unsupported source name {path.name!r}; use subflow.db or test_flow.db."
        )
    return name


def _read_source(path: Path) -> tuple[Any, MetaData, list[str]]:
    if not path.is_file():
        raise FileNotFoundError(f"SQLite source not found: {path}")

    sqlite_engine = create_engine(f"sqlite:///{path.resolve().as_posix()}")
    reflected = MetaData()
    reflected.reflect(bind=sqlite_engine)
    found = set(reflected.tables)
    expected = set(Base.metadata.tables)
    missing = sorted(expected - found)
    unexpected = sorted(found - expected)
    if missing or unexpected:
        sqlite_engine.dispose()
        details = []
        if missing:
            details.append("missing tables: " + ", ".join(missing))
        if unexpected:
            details.append("unrecognized tables: " + ", ".join(unexpected))
        raise ValueError(f"{path.name} schema does not match the app models ({'; '.join(details)}).")
    return sqlite_engine, reflected, sorted(expected)


def _rows_for_table(sqlite_engine: Any, reflected: MetaData, table_name: str) -> list[dict[str, Any]]:
    table = reflected.tables[table_name]
    with sqlite_engine.connect() as connection:
        return [dict(row) for row in connection.execute(select(table)).mappings()]


def _copy_source(path: Path, apply: bool) -> None:
    schema = _source_schema(path)
    sqlite_engine, reflected, table_names = _read_source(path)
    try:
        row_counts = {
            name: len(_rows_for_table(sqlite_engine, reflected, name))
            for name in table_names
        }
        total = sum(row_counts.values())
        print(f"{path}: {total} rows across {len(table_names)} tables -> schema {schema}")
        for name in table_names:
            print(f"  {name}: {row_counts[name]} rows")

        if not apply:
            return

        # Keep the source database's PK/FK values and normal app table layouts.
        with engine.begin() as connection:
            connection.execute(text(f'CREATE SCHEMA IF NOT EXISTS "{schema}"'))
            schema_connection = connection.execution_options(
                schema_translate_map={None: schema}
            )
            Base.metadata.create_all(bind=schema_connection)

            for table in Base.metadata.sorted_tables:
                rows = _rows_for_table(sqlite_engine, reflected, table.name)
                if not rows:
                    continue
                primary_keys = [column.name for column in table.primary_key.columns]
                if not primary_keys:
                    schema_connection.execute(table.insert(), rows)
                    continue

                # Upsert makes reruns safe and refreshes rows from the local source.
                statement = insert(table).values(rows)
                mutable_columns = {
                    column.name: getattr(statement.excluded, column.name)
                    for column in table.columns
                    if column.name not in primary_keys
                }
                if mutable_columns:
                    statement = statement.on_conflict_do_update(
                        index_elements=[table.c[name] for name in primary_keys],
                        set_=mutable_columns,
                    )
                else:
                    statement = statement.on_conflict_do_nothing(
                        index_elements=[table.c[name] for name in primary_keys]
                    )
                schema_connection.execute(statement)

            # Move generated integer sequences forward after explicit ID inserts.
            for table in Base.metadata.sorted_tables:
                identity_columns = [
                    column.name
                    for column in table.primary_key.columns
                    if column.autoincrement is True or column.autoincrement == "auto"
                ]
                if len(identity_columns) != 1:
                    continue
                table_name = table.name.replace("'", "''")
                column_name = identity_columns[0].replace("'", "''")
                schema_connection.execute(
                    text(
                        "SELECT setval(pg_get_serial_sequence(:qualified_table, :column_name), "
                        "GREATEST(COALESCE((SELECT MAX(\"" + column_name + "\") FROM \""
                        + schema + "\".\"" + table_name + "\"), 1), 1), "
                        "EXISTS (SELECT 1 FROM \"" + schema + "\".\"" + table_name + "\"))"
                    ),
                    {"qualified_table": f"{schema}.{table.name}", "column_name": identity_columns[0]},
                )

        print(f"Imported {total} rows into schema {schema}.")
    finally:
        sqlite_engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "sources",
        nargs="*",
        type=Path,
        default=list(DEFAULT_SOURCES),
        help="SQLite database files (default: subflow.db test_flow.db)",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Write to PostgreSQL; without this flag, only inspect and count rows.",
    )
    args = parser.parse_args()

    if args.apply and not settings.DATABASE_URL.startswith(("postgresql://", "postgresql+")):
        parser.error("--apply requires DATABASE_URL to point to a PostgreSQL database.")

    for path in args.sources:
        _copy_source(path, args.apply)

    if not args.apply:
        print("No destination data was changed. Pass --apply to perform the transfer.")


if __name__ == "__main__":
    main()
