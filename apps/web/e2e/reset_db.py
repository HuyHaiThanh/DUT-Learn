"""Destructive reset restricted to the synthetic E2E database, never dev 5433."""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "services/api"))

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url


def main():
    url = make_url(os.environ["DUT_DATABASE_URL"])
    if (url.drivername != "postgresql+psycopg" or url.host != "127.0.0.1"
            or url.port != 5438 or url.database != "dutlearn" or url.query
            or os.environ.get("COMPOSE_PROJECT_NAME") != "dut_e2e"):
        raise RuntimeError("Từ chối reset DB ngoài dut_e2e tại 127.0.0.1:5438/dutlearn")
    with create_engine(url).begin() as connection:
        connection.execute(text("DROP SCHEMA public CASCADE"))
        connection.execute(text("CREATE SCHEMA public"))


if __name__ == "__main__":
    main()
