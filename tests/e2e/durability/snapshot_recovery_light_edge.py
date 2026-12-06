# Copyright 2024 Memgraph Ltd.
#
# Use of this software is governed by the Business Source License
# included in the file licenses/BSL.txt; by using this file, you agree to be bound by the terms of the Business Source
# License, and you may not use this file except in compliance with the Business Source License.
#
# As of the Change Date specified in that file, in accordance with
# the Business Source License, use of this software will be governed
# by the Apache License, Version 2.0, included in the file
# licenses/APL.txt.

# Light-edge variant of snapshot_recovery.py. Drives a snapshot+WAL save then a
# recover-on-startup cycle for a light-edge storage instance and asserts the
# topology (vertices, edges, edge properties) survives the round-trip. Light
# edges require --storage-properties-on-edges=true. The flag is set explicitly.

import os
from pathlib import Path
import sys

from common import connect, execute_and_fetch_all, get_data_path, get_logs_path
import interactive_mg_runner
import pytest

interactive_mg_runner.SCRIPT_DIR = os.path.dirname(os.path.realpath(__file__))
interactive_mg_runner.PROJECT_DIR = os.path.normpath(
    os.path.join(interactive_mg_runner.SCRIPT_DIR, "..", "..", "..", "..")
)
interactive_mg_runner.BUILD_DIR = os.path.normpath(os.path.join(interactive_mg_runner.PROJECT_DIR, "build"))
interactive_mg_runner.MEMGRAPH_BINARY = os.path.normpath(os.path.join(interactive_mg_runner.BUILD_DIR, "memgraph"))

FILE = "snapshot_recovery_light_edge"


@pytest.fixture(autouse=True)
def cleanup_after_test():
    yield
    interactive_mg_runner.kill_all(keep_directories=False)


@pytest.fixture
def test_name(request):
    return request.node.name


# Flags that turn on light edges. Light edges require properties-on-edges.
LIGHT_EDGE_FLAGS = [
    "--storage-properties-on-edges=true",
    "--storage-light-edge",
]


def memgraph_instances(test_name):
    return {
        "default": {
            "args": [
                "--log-level=TRACE",
                "--also-log-to-stderr",
                "--data-recovery-on-startup=false",
                "--storage-snapshot-interval-sec=1000",
                "--storage-wal-enabled=true",
                "--storage-snapshot-on-exit=false",
            ]
            + LIGHT_EDGE_FLAGS,
            "log_file": f"{get_logs_path(FILE, test_name)}/default.log",
            "data_directory": get_data_path(FILE, test_name),
        },
        "recover_on_startup": {
            "args": [
                "--log-level=TRACE",
                "--also-log-to-stderr",
                "--data-recovery-on-startup=true",
                "--storage-snapshot-interval-sec=1000",
                "--storage-wal-enabled=true",
                "--storage-snapshot-on-exit=false",
            ]
            + LIGHT_EDGE_FLAGS,
            "log_file": f"{get_logs_path(FILE, test_name)}/recover_on_startup.log",
            "data_directory": get_data_path(FILE, test_name),
        },
    }


def create_snapshot_dataset(cursor):
    # A small connected graph with edge properties, self-loops and
    # multiple edges between the same pair (exercises the light-edge writer).
    execute_and_fetch_all(cursor, "CREATE (a:N {id: 0})-[:E {w: 10}]->(b:N {id: 1});")
    execute_and_fetch_all(cursor, "MATCH (a:N {id: 0}), (b:N {id: 1}) CREATE (a)-[:E {w: 11}]->(b);")
    execute_and_fetch_all(cursor, "MATCH (a:N {id: 0}) CREATE (a)-[:E {w: 99}]->(a);")  # self-loop


def create_wal_dataset(cursor):
    # Written after CREATE SNAPSHOT so restart must recover both snapshot and WAL.
    execute_and_fetch_all(cursor, "MATCH (b:N {id: 1}) CREATE (b)-[:E {w: 20}]->(:N {id: 2});")


def topology(cursor):
    vertices = execute_and_fetch_all(cursor, "MATCH (n:N) RETURN n.id ORDER BY n.id;")
    edges = execute_and_fetch_all(
        cursor,
        "MATCH (a:N)-[e:E]->(b:N) RETURN a.id, b.id, e.w ORDER BY a.id, b.id, e.w;",
    )
    return [tuple(r) for r in vertices], [tuple(r) for r in edges]


def test_snapshot_wal_recovery_light_edge(test_name):
    # 1) Write initial dataset, explicitly create and verify a snapshot, then write WAL changes.
    interactive_mg_runner.start(memgraph_instances(test_name), "default")
    connection = connect(host="localhost", port=7687)
    cursor = connection.cursor()
    create_snapshot_dataset(cursor)

    snapshot_result = execute_and_fetch_all(cursor, "CREATE SNAPSHOT;")
    assert len(snapshot_result) == 1 and len(snapshot_result[0]) == 1
    snapshot_path = snapshot_result[0][0]
    assert isinstance(snapshot_path, str) and snapshot_path
    snapshot_file = Path(snapshot_path)
    assert snapshot_file.exists() and snapshot_file.is_file(), f"Expected snapshot file at {snapshot_path}"

    create_wal_dataset(cursor)
    before = topology(cursor)
    assert before[0] == [(0,), (1,), (2,)]
    assert before[1] == [(0, 0, 99), (0, 1, 10), (0, 1, 11), (1, 2, 20)]
    interactive_mg_runner.kill_all()
    assert snapshot_file.exists() and snapshot_file.is_file(), f"Snapshot file missing before recovery: {snapshot_path}"

    # 2) Recover on startup from snapshot + WAL and assert identical topology.
    interactive_mg_runner.start(memgraph_instances(test_name), "recover_on_startup")
    connection = connect(host="localhost", port=7687)
    cursor = connection.cursor()
    after = topology(cursor)
    interactive_mg_runner.kill_all(keep_directories=False)

    assert after == before, f"Topology changed across recovery: before={before} after={after}"


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-rA"]))
