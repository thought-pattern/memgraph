# Copyright 2022 Memgraph Ltd.
#
# Use of this software is governed by the Business Source License
# included in the file licenses/BSL.txt; by using this file, you agree to be bound by the terms of the Business Source
# License, and you may not use this file except in compliance with the Business Source License.
#
# As of the Change Date specified in that file, in accordance with
# the Business Source License, use of this software will be governed
# by the Apache License, Version 2.0, included in the file
# licenses/APL.txt.

from common import connect, execute_and_fetch_all
import mgclient
import pytest


# The fixture here is more complex because the connection has to be
# parameterized based on the test parameters (info has to be available on both
# sides).
#
# https://docs.pytest.org/en/latest/example/parametrize.html#indirect-parametrization
# is not an elegant/feasible solution here.
#
# The solution was independently developed and then I stumbled upon the same
# approach here https://stackoverflow.com/a/68286553/4888809 which I think is
# optimal.
@pytest.fixture(scope="function")
def connection():
    all_connections = []
    main_connections = {}

    def inner_connection(port, role):
        conn = connect(host="localhost", port=port)
        all_connections.append(conn)
        if role == "main":
            main_connections[port] = conn
        else:
            main_connections.pop(port, None)
        return conn

    try:
        yield inner_connection
    finally:
        try:
            # Only main instances can be cleaned up because replicas do NOT accept
            # writes.
            for conn in main_connections.values():
                try:
                    cursor = conn.cursor()
                    execute_and_fetch_all(cursor, "MATCH (n) DETACH DELETE n;")
                except (mgclient.OperationalError, mgclient.InterfaceError):
                    pass
        finally:
            for conn in all_connections:
                try:
                    conn.close()
                except Exception:
                    pass


def pytest_addoption(parser):
    parser.addoption("--with-props", action="store_true", default=False, help="Run tests with properties enabled")
