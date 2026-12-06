"""Shared fixtures. fresh_database needs `docker compose up -d db` and a .env."""

import os
import uuid
from collections.abc import Iterator
from dataclasses import replace

import pytest
from dotenv import find_dotenv, load_dotenv

from crime_pipeline import db
from crime_pipeline.config import Settings, load_settings


@pytest.fixture
def fresh_database(monkeypatch) -> Iterator[Settings]:
    """Create an empty database, point the CLI at it, drop it afterwards."""
    load_dotenv(find_dotenv(usecwd=True))
    admin = load_settings(os.environ)
    name = f"test_init_db_{uuid.uuid4().hex[:8]}"
    with db.connect(admin, autocommit=True) as conn:
        conn.execute(f'CREATE DATABASE "{name}"')
    monkeypatch.setenv("POSTGRES_DB", name)
    try:
        yield replace(admin, db_name=name)
    finally:
        with db.connect(admin, autocommit=True) as conn:
            conn.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
