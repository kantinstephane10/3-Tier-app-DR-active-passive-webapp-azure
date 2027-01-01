"""Run from a private operator host once before the first GovPermit promotion."""

import getpass
import os

import psycopg
from psycopg import sql

from .store import initialize


def main():
    host = input("Writer FQDN: ").strip()
    if not host.endswith(".postgres.database.azure.com"):
        raise SystemExit("Expected the Azure PostgreSQL writer FQDN")
    params = dict(
        host=host,
        dbname="govpermit",
        user="gpoperator",
        password=getpass.getpass("Operator password: "),
    )
    runtime = getpass.getpass("New gp_runtime password (24+ URL-safe characters): ")
    if (
        len(runtime) < 24
        or not runtime.isascii()
        or not runtime.replace("-", "").replace("_", "").isalnum()
    ):
        raise SystemExit("Use only letters, digits, dash and underscore")
    os.environ.update(
        GOV_MODE="azure",
        GOV_DSN=psycopg.conninfo.make_conninfo(**params),
        GOV_CA=os.environ.get("GOV_CA", "/etc/ssl/certs/ca-certificates.crt"),
    )
    initialize()
    with psycopg.connect(
        **params, sslmode="verify-full", sslrootcert=os.environ["GOV_CA"]
    ) as con:
        if con.execute("SELECT 1 FROM pg_roles WHERE rolname='gp_runtime'").fetchone():
            raise SystemExit("Runtime role already exists. Rotate it separately.")
        con.execute(
            sql.SQL("CREATE ROLE gp_runtime LOGIN PASSWORD {}").format(
                sql.Literal(runtime)
            )
        )
        con.execute("GRANT CONNECT ON DATABASE govpermit TO gp_runtime")
        con.execute("GRANT USAGE ON SCHEMA public TO gp_runtime")
        con.execute("GRANT SELECT,INSERT,UPDATE ON people,cases TO gp_runtime")
        con.execute("GRANT SELECT,INSERT,DELETE ON challenges,sessions TO gp_runtime")
        con.execute("GRANT SELECT,INSERT,UPDATE(seen) ON events TO gp_runtime")
        con.execute("GRANT SELECT ON jobs TO gp_runtime")
        con.execute(
            "GRANT USAGE,SELECT ON ALL SEQUENCES IN SCHEMA public TO gp_runtime"
        )
    print("Schema and runtime permissions ready.")


if __name__ == "__main__":
    main()
