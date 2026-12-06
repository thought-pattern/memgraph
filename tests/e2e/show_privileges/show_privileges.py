# Copyright 2025 Memgraph Ltd.
#
# Use of this software is governed by the Business Source License
# included in the file licenses/BSL.txt; by using this file, you agree to be bound by the terms of the Business Source
# License, and you may not use this file except in compliance with the Business Source License.
#
# As of the Change Date specified in that file, in accordance with
# the Business Source License, use of this software will be governed
# by the Apache License, Version 2.0, included in the file
# licenses/APL.txt.

from contextlib import contextmanager
import sys

from common import *
import mgclient
import pytest


@contextmanager
def _temporary_privileged_role(cursor, role_name="show_privileges_test_role"):
    execute_and_fetch_all(cursor, f"CREATE ROLE {role_name};")
    try:
        execute_and_fetch_all(cursor, f"GRANT ALL PRIVILEGES TO ROLE {role_name};")
        try:
            execute_and_fetch_all(cursor, f"GRANT DATABASE * TO ROLE {role_name};")
        except mgclient.DatabaseError as e:
            if "enterprise" not in str(e).lower():
                raise
        yield role_name
    finally:
        execute_and_fetch_all(cursor, f"DROP ROLE {role_name};")


def test_show_privileges_basic(connect):
    """Test basic SHOW PRIVILEGES functionality without ON clause."""
    cursor = connect.cursor()

    # Test that users require ON clause in multi-database environment
    databases = execute_and_fetch_all(cursor, "SHOW DATABASES;")
    if len(databases) > 1:
        with pytest.raises(
            mgclient.DatabaseError,
            match="requires database specification|ON MAIN|ON CURRENT|ON DATABASE",
        ):
            execute_and_fetch_all(cursor, "SHOW PRIVILEGES FOR USER admin;")
    else:
        result = execute_and_fetch_all(cursor, "SHOW PRIVILEGES FOR USER admin;")
        assert len(result) > 0, "Should return all privileges for user in single-database environment"

    # Test that roles can use SHOW PRIVILEGES without ON clause
    with _temporary_privileged_role(cursor, "show_priv_basic_role") as role_name:
        result = execute_and_fetch_all(cursor, f"SHOW PRIVILEGES FOR {role_name};")
        assert len(result) > 0, "Should return privileges for role without ON clause"


def test_show_privileges_role_without_on_clause(connect):
    """Test that roles can use SHOW PRIVILEGES without ON clause."""
    cursor = connect.cursor()

    with _temporary_privileged_role(cursor, "show_priv_no_on_role") as role_name:
        result = execute_and_fetch_all(cursor, f"SHOW PRIVILEGES FOR {role_name};")
        assert len(result) > 0, f"Should return privileges for {role_name} without ON clause"

        # Verify that the result contains expected privilege information
        # Should have at least basic privileges like CREATE, DELETE, MATCH, etc.
        privilege_names = [row[0] for row in result]
        expected_privileges = ["CREATE", "DELETE", "MATCH", "MERGE", "SET", "REMOVE", "INDEX", "STATS", "AUTH"]
        found_privileges = [priv for priv in expected_privileges if priv in privilege_names]
        assert len(found_privileges) > 0, f"Should find basic privileges, found: {found_privileges}"


def test_show_privileges_role_with_on_clause(connect):
    """Test that roles can also use SHOW PRIVILEGES with ON clause."""
    cursor = connect.cursor()

    # Test with admin_role using ON MAIN
    try:
        result = execute_and_fetch_all(cursor, "SHOW PRIVILEGES FOR admin_role ON MAIN;")
        assert len(result) > 0, "Should return privileges for admin_role with ON MAIN"
    except Exception as e:
        # This might fail in non-enterprise builds
        assert "enterprise" in str(e).lower() or "ON MAIN" in str(e)

    # Test with admin_role using ON CURRENT
    try:
        result = execute_and_fetch_all(cursor, "SHOW PRIVILEGES FOR admin_role ON CURRENT;")
        assert len(result) > 0, "Should return privileges for admin_role with ON CURRENT"
    except Exception as e:
        # This might fail in non-enterprise builds
        assert "enterprise" in str(e).lower() or "ON CURRENT" in str(e)

    # Test with admin_role using ON DATABASE
    try:
        result = execute_and_fetch_all(cursor, "SHOW PRIVILEGES FOR admin_role ON DATABASE memgraph;")
        assert len(result) > 0, "Should return privileges for admin_role with ON DATABASE"
    except Exception as e:
        # This might fail in non-enterprise builds
        assert "enterprise" in str(e).lower() or "ON DATABASE" in str(e)


def test_show_privileges_user_vs_role_behavior(connect):
    """Test the difference in behavior between users and roles for SHOW PRIVILEGES."""
    cursor = connect.cursor()

    # Test user behavior - should require ON clause in multi-database environment
    databases = execute_and_fetch_all(cursor, "SHOW DATABASES;")
    if len(databases) > 1:
        with pytest.raises(
            mgclient.DatabaseError,
            match="requires database specification|ON MAIN|ON CURRENT|ON DATABASE",
        ):
            execute_and_fetch_all(cursor, "SHOW PRIVILEGES FOR USER admin;")
    else:
        result = execute_and_fetch_all(cursor, "SHOW PRIVILEGES FOR USER admin;")
        assert len(result) > 0, "Should return all privileges for user in single-database environment"

    # Test role behavior - should work without ON clause
    with _temporary_privileged_role(cursor, "show_priv_vs_user_role") as role_name:
        result = execute_and_fetch_all(cursor, f"SHOW PRIVILEGES FOR {role_name};")
        assert len(result) > 0, "Role should work without ON clause"


def test_show_privileges_on_main(connect):
    """Test SHOW PRIVILEGES ON MAIN functionality."""
    cursor = connect.cursor()

    # Set main database for admin
    execute_and_fetch_all(cursor, "SET MAIN DATABASE memgraph FOR USER admin;")

    # Test ON MAIN
    result = execute_and_fetch_all(cursor, "SHOW PRIVILEGES FOR USER admin ON MAIN;")
    assert len(result) > 0, "Should return privileges for admin on main database"


def test_show_privileges_on_current(connect):
    """Test SHOW PRIVILEGES ON CURRENT functionality."""
    cursor = connect.cursor()

    # Use a database first
    execute_and_fetch_all(cursor, "USE DATABASE memgraph;")

    # Test ON CURRENT
    result = execute_and_fetch_all(cursor, "SHOW PRIVILEGES FOR USER admin ON CURRENT;")
    assert len(result) > 0, "Should return privileges for admin on current database"


def test_show_privileges_on_database(connect):
    """Test SHOW PRIVILEGES ON DATABASE functionality."""
    cursor = connect.cursor()

    # Test ON DATABASE with specific database
    result = execute_and_fetch_all(cursor, "SHOW PRIVILEGES FOR USER admin ON DATABASE memgraph;")
    assert len(result) > 0, "Should return privileges for admin on specified database"

    # Test with database name containing special characters
    try:
        result = execute_and_fetch_all(cursor, "SHOW PRIVILEGES FOR USER admin ON DATABASE `test-db`;")
        assert len(result) > 0, "Should return privileges for admin on database with special characters"
    except Exception:
        # Expected to fail in single db mode
        assert len(execute_and_fetch_all(cursor, "SHOW DATABASES;")) == 1


def test_show_privileges_enterprise_only_features(connect):
    """Test that enterprise-only features throw appropriate errors in non-enterprise builds."""
    cursor = connect.cursor()

    # These should work in enterprise builds but may throw errors in non-enterprise builds
    try:
        result = execute_and_fetch_all(cursor, "SHOW PRIVILEGES FOR USER admin ON MAIN;")
        # If this succeeds, we're in enterprise mode
        assert len(result) > 0, "Should return privileges for admin on main database"
    except Exception as e:
        # In non-enterprise builds, this should throw an error
        assert "ON MAIN is only available in enterprise edition" in str(e) or "enterprise" in str(e).lower()

    try:
        result = execute_and_fetch_all(cursor, "SHOW PRIVILEGES FOR USER admin ON CURRENT;")
        # If this succeeds, we're in enterprise mode
        assert len(result) > 0, "Should return privileges for admin on current database"
    except Exception as e:
        # In non-enterprise builds, this should throw an error
        assert "ON CURRENT is only available in enterprise edition" in str(e) or "enterprise" in str(e).lower()

    try:
        result = execute_and_fetch_all(cursor, "SHOW PRIVILEGES FOR USER admin ON DATABASE memgraph;")
        # If this succeeds, we're in enterprise mode
        assert len(result) > 0, "Should return privileges for admin on specified database"
    except Exception as e:
        # In non-enterprise builds, this should throw an error
        assert "ON DATABASE is only available in enterprise edition" in str(e) or "enterprise" in str(e).lower()


def test_show_privileges_error_cases(connect):
    """Test error cases for SHOW PRIVILEGES with database specification."""
    cursor = connect.cursor()

    # Test with non-existent user
    with pytest.raises(mgclient.DatabaseError, match="(?i)no user found|doesn't exist|enterprise"):
        execute_and_fetch_all(cursor, "SHOW PRIVILEGES FOR nonexistent_user ON MAIN;")

    # Test with non-existent role
    with pytest.raises(mgclient.DatabaseError, match="User or role 'nonexistent_role' doesn't exist"):
        execute_and_fetch_all(cursor, "SHOW PRIVILEGES FOR nonexistent_role;")

    # Test with non-existent database
    with pytest.raises(mgclient.DatabaseError, match="(?i)unknown database|doesn't exist|enterprise"):
        execute_and_fetch_all(cursor, "SHOW PRIVILEGES FOR USER admin ON DATABASE nonexistent_db;")

    # Test syntax errors
    with pytest.raises(
        mgclient.DatabaseError, match="(?i)syntax|mismatched input|extraneous input|no viable alternative|line 1:"
    ):
        execute_and_fetch_all(cursor, "SHOW PRIVILEGES FOR USER admin ON;")

    with pytest.raises(
        mgclient.DatabaseError, match="(?i)syntax|mismatched input|extraneous input|no viable alternative|line 1:"
    ):
        execute_and_fetch_all(cursor, "SHOW PRIVILEGES FOR USER admin ON DATABASE;")


def test_show_privileges_no_main_database(connect):
    """Test SHOW PRIVILEGES ON MAIN when user has no main database set."""
    cursor = connect.cursor()

    # Clear main database for admin
    try:
        execute_and_fetch_all(cursor, 'SET MAIN DATABASE "" FOR USER admin;')
    except Exception:
        pass  # May not be supported in all builds

    # Test ON MAIN without main database set
    try:
        result = execute_and_fetch_all(cursor, "SHOW PRIVILEGES FOR USER admin ON MAIN;")
        # If this succeeds, we're in enterprise mode and it should work
        assert len(result) > 0, "Should return privileges for admin on main database"
    except Exception as e:
        # Should throw error about no default database
        assert "no default database" in str(e).lower() or "enterprise" in str(e).lower()


def test_show_privileges_no_current_database(connect):
    """Test SHOW PRIVILEGES ON CURRENT when no current database is set."""
    cursor = connect.cursor()

    # Test ON CURRENT without current database
    try:
        result = execute_and_fetch_all(cursor, "SHOW PRIVILEGES FOR USER admin ON CURRENT;")
        # If this succeeds, we're in enterprise mode and it should work
        assert len(result) > 0, "Should return privileges for admin on current database"
    except Exception as e:
        # Should throw error about no current database
        assert "no current database" in str(e).lower() or "enterprise" in str(e).lower()


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-rA"]))
