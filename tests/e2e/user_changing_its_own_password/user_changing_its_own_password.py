# Copyright 2023 Memgraph Ltd.
#
# Use of this software is governed by the Business Source License
# included in the file licenses/BSL.txt; by using this file, you agree to be bound by the terms of the Business Source
# License, and you may not use this file except in compliance with the Business Source License.
#
# As of the Change Date specified in that file, in accordance with
# the Business Source License, use of this software will be governed
# by the Apache License, Version 2.0, included in the file
# licenses/APL.txt.

import sys

from neo4j import GraphDatabase
from neo4j.exceptions import AuthError
import pytest

URI = "bolt://localhost:7687"


def execute_query(query: str, AUTH):
    with GraphDatabase.driver(URI, auth=AUTH) as driver:
        with driver.session() as session:
            return list(session.run(query))


def drop_user_if_possible(username: str, auth_candidates):
    for auth in auth_candidates:
        try:
            execute_query(f"DROP USER {username};", auth)
            return
        except Exception:
            pass


@pytest.fixture
def admin_account():
    execute_query("CREATE USER IF NOT EXISTS admin IDENTIFIED BY 'testpassword';", ("", ""))
    execute_query("SET PASSWORD TO 'newPassword' REPLACE 'testpassword';", ("admin", "testpassword"))
    try:
        yield ("admin", "newPassword")
    finally:
        drop_user_if_possible("admin", [("admin", "newPassword"), ("admin", "testpassword"), ("", "")])


@pytest.fixture
def user_account(admin_account):
    execute_query("CREATE USER IF NOT EXISTS user IDENTIFIED BY 'testpassword';", admin_account)
    execute_query("SET PASSWORD TO 'newPassword' REPLACE 'testpassword';", ("user", "testpassword"))
    try:
        yield ("user", "newPassword")
    finally:
        drop_user_if_possible("user", [admin_account])


def test_admin():
    try:
        execute_query("CREATE USER IF NOT EXISTS admin IDENTIFIED BY 'testpassword';", ("", ""))
        execute_query("SET PASSWORD TO 'newPassword' REPLACE 'testpassword';", ("admin", "testpassword"))
        assert "admin" == execute_query("SHOW CURRENT USER;", ("admin", "newPassword"))[0]["user"]
    finally:
        drop_user_if_possible("admin", [("admin", "newPassword"), ("admin", "testpassword"), ("", "")])


def test_wrong_credentials(admin_account):
    with pytest.raises(AuthError):
        execute_query("SHOW CURRENT USER;", ("admin", "testpassword"))


def test_right_credentials(admin_account):
    assert "admin" == execute_query("SHOW CURRENT USER;", admin_account)[0]["user"]


# First user is admin (has all permissions), second user has no permissions
def test_user(admin_account):
    try:
        execute_query("CREATE USER IF NOT EXISTS user IDENTIFIED BY 'testpassword';", admin_account)
        execute_query("SET PASSWORD TO 'newPassword' REPLACE 'testpassword';", ("user", "testpassword"))
        assert "user" == execute_query("SHOW CURRENT USER;", ("user", "newPassword"))[0]["user"]
    finally:
        drop_user_if_possible("user", [admin_account])


def test_wrong_credentials_user(user_account):
    with pytest.raises(AuthError):
        execute_query("SHOW CURRENT USER;", ("user", "testpassword"))


def test_right_credentials_user(user_account):
    assert "user" == execute_query("SHOW CURRENT USER;", user_account)[0]["user"]


def test_multi_tenant(admin_account, user_account):
    try:
        execute_query("CREATE DATABASE db1;", admin_account)
        execute_query("GRANT DATABASE db1 TO user;", admin_account)
        execute_query("SET MAIN DATABASE db1 FOR user;", admin_account)
        execute_query("DENY DATABASE memgraph FROM user;", admin_account)
        execute_query("SET PASSWORD TO 'anotherPassword' REPLACE 'newPassword';", user_account)
        assert "user" == execute_query("SHOW CURRENT USER;", ("user", "anotherPassword"))[0]["user"]
    finally:
        try:
            execute_query("DROP DATABASE db1 FORCE;", admin_account)
        except Exception:
            pass


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-rA"]))
