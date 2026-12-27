"""
schema.py - writes database/schema.sql from the SQLAlchemy models.

    python -m database.schema

The application creates its tables from models.py. schema.sql documents the same
tables in plain SQL; tests/test_app.py fails if the two ever differ.
"""
from pathlib import Path

from sqlalchemy.dialects import sqlite
from sqlalchemy.schema import CreateIndex, CreateTable

from .models import db

SCHEMA_FILE = Path(__file__).with_name("schema.sql")


def schema_sql() -> str:
    parts = ["-- FireSafe database schema (SQLite).",
             "-- Generated from database/models.py with: python -m database.schema", "PRAGMA foreign_keys = ON;"]
    dialect = sqlite.dialect()
    for table in db.metadata.sorted_tables:
        parts.append(str(CreateTable(table).compile(dialect=dialect)).strip() + ";")
        for index in sorted(table.indexes, key=lambda i: i.name):
            parts.append(str(CreateIndex(index).compile(dialect=dialect)).strip() + ";")
    lines = "\n\n".join(parts).replace("\t", "    ").splitlines()
    return "\n".join(line.rstrip() for line in lines) + "\n"


if __name__ == "__main__":
    SCHEMA_FILE.write_text(schema_sql(), encoding="utf-8", newline="\n")
    print(f"Written: {SCHEMA_FILE.name}")
