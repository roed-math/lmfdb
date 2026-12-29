"""
Tests of lmfdb_utils.schema, which need a PostgreSQL server where they may
create roles and tables: set LMFDB_UTILS_TEST_DATABASE to the name of an empty
database there, and PGHOST, PGPORT, PGUSER and PGPASSWORD to connect to it as a
superuser.  Everything they create is dropped again.
"""
import os

import pytest

from lmfdb_utils import schema

DATABASE = os.environ.get("LMFDB_UTILS_TEST_DATABASE")
pytestmark = pytest.mark.skipif(not DATABASE, reason="set LMFDB_UTILS_TEST_DATABASE")

ROLE, GROUP = "lmfdb_utils_test_web", "lmfdb_utils_test_group"


@pytest.fixture(scope="module")
def db():
    from psycodict.database import PostgresDatabase
    db = PostgresDatabase(
        dbname=DATABASE,
        host=os.environ.get("PGHOST", "localhost"),
        port=int(os.environ["PGPORT"]),
        user=os.environ["PGUSER"],
        password=os.environ.get("PGPASSWORD", ""),
        create=True,
    )
    assert not db.tablenames and not schema._table_exists(db, "kwl_knowls"), "the test database is not empty"
    execute(db, "CREATE ROLE %s" % GROUP)
    execute(db, "CREATE ROLE %s IN ROLE %s" % (ROLE, GROUP))
    schema.create_tables(db)
    yield db
    execute(db, "DROP TABLE kwl_knowls, kwl_locks")
    execute(db, "DROP SCHEMA userdb CASCADE")
    execute(db, "DROP ROLE %s, %s" % (ROLE, GROUP))


def execute(db, command):
    from psycodict import SQL
    return db._execute(SQL(command))


def may(db, privilege, table):
    return execute(db, "SELECT has_any_column_privilege('%s', '%s', '%s')" % (ROLE, table, privilege)).fetchone()[0]


def test_edit_then_read_only(db):
    schema.grant_website_access(db, ROLE)
    assert may(db, "UPDATE", "kwl_knowls") and may(db, "INSERT", "userdb.users")
    schema.grant_website_access(db, ROLE, edit=False)
    assert may(db, "SELECT", "kwl_knowls") and may(db, "SELECT", "userdb.users")
    assert not may(db, "UPDATE", "kwl_knowls") and not may(db, "INSERT", "userdb.users")
    assert not may(db, "SELECT", "userdb.tokens")


@pytest.mark.parametrize("privilege, table", [
    ("INSERT", "kwl_knowls"),
    ("UPDATE (content)", "kwl_knowls"),
    ("DELETE", "kwl_knowls"),
    ("TRUNCATE", "kwl_knowls"),
    ("TRIGGER", "kwl_knowls"),
    ("REFERENCES", "userdb.users"),
    ("SELECT", "userdb.users"),
    ("SELECT", "userdb.tokens"),
])
@pytest.mark.parametrize("grantee", [GROUP, "PUBLIC"])
def test_read_only_reports_inherited_privileges(db, privilege, table, grantee):
    execute(db, "GRANT %s ON %s TO %s" % (privilege, table, grantee))
    try:
        with pytest.raises(RuntimeError, match="%s %s" % (table, privilege.split()[0])):
            schema.grant_website_access(db, ROLE, edit=False)
    finally:
        execute(db, "REVOKE %s ON %s FROM %s" % (privilege, table, grantee))
    schema.grant_website_access(db, ROLE, edit=False)
