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

import os
import shutil
import tempfile
import typing

import mgclient
import pytest


def reset_database(cursor: mgclient.Cursor) -> None:
    execute_and_fetch_all(cursor, "MATCH (n) DETACH DELETE n")
    snapshot_path = execute_and_fetch_all(cursor, "CREATE SNAPSHOT;")[0][0]
    with tempfile.TemporaryDirectory() as tmpdir:
        copied_path = os.path.join(tmpdir, "empty.snapshot")
        shutil.copy2(snapshot_path, copied_path)
        execute_and_fetch_all(cursor, f'RECOVER SNAPSHOT "{copied_path}" FORCE')


@pytest.fixture(scope="function")
def cursor(**kwargs) -> mgclient.Cursor:
    connection = mgclient.connect(host="localhost", port=7687, **kwargs)
    connection.autocommit = True
    cur = connection.cursor()
    reset_database(cur)
    yield cur
    connection.close()


def execute_and_fetch_all(cursor: mgclient.Cursor, query: str, params: dict = dict()) -> typing.List[tuple]:
    cursor.execute(query, params)
    return cursor.fetchall()


def are_results_equal(result1, result2):
    if len(result1) != len(result2):
        return False

    return sorted(result1) == sorted(result2)
