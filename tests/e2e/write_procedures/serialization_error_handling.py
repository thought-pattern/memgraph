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

import multiprocessing
import queue
import sys
import threading

from common import connect, execute_and_fetch_all
import mgclient
import pytest


def tx1_lock_vertex(conn_params, locked_barrier, done_barrier):
    connection = mgclient.connect(**conn_params)
    connection.autocommit = False
    cursor = connection.cursor()

    try:
        cursor.execute("MATCH (v:TestNode {id: 1}) SET v.prop = 'locked'")
        cursor.fetchall()
        locked_barrier.wait(timeout=10)
        done_barrier.wait(timeout=10)
    except Exception:
        locked_barrier.abort()
        done_barrier.abort()
        raise
    finally:
        try:
            connection.rollback()
        except Exception:
            pass
        connection.close()


def tx2_query_module(conn_params, locked_barrier, done_barrier, result_queue):
    locked_barrier.wait(timeout=10)

    connection = mgclient.connect(**conn_params)
    connection.autocommit = False
    cursor = connection.cursor()

    rows = []
    db_error = None
    try:
        try:
            cursor.execute(
                "MATCH (v:TestNode {id: 1}) "
                "CALL write.set_property_wrapped(v, 'prop', 'modified_by_tx2') "
                "YIELD success, error "
                "RETURN success, error"
            )
            rows = cursor.fetchall()
            connection.commit()
        except mgclient.DatabaseError as exc:
            db_error = str(exc)
        result_queue.put({"rows": rows, "db_error": db_error})
    finally:
        try:
            done_barrier.wait(timeout=10)
        except threading.BrokenBarrierError:
            pass
        try:
            connection.rollback()
        except Exception:
            pass
        connection.close()


def test_serialization_error_in_query_module():
    """Tests for a specific issue: when a query module catches a serialization
    error itself, the transaction enters a poisoned state where it cannot
    be committed, and aborts the server. This test ensures the conflicting
    transaction reaches its serialization error path and the server remains healthy.
    """
    cleanup_cursor = connect().cursor()
    execute_and_fetch_all(cleanup_cursor, "MATCH (n:TestNode) DELETE n")

    execute_and_fetch_all(cleanup_cursor, "CREATE (v:TestNode {id: 1})")

    conn_params = {"host": "localhost", "port": 7687}
    locked_barrier = multiprocessing.Barrier(2)
    done_barrier = multiprocessing.Barrier(2)
    result_queue = multiprocessing.Queue()

    tx1_process = multiprocessing.Process(target=tx1_lock_vertex, args=(conn_params, locked_barrier, done_barrier))
    tx2_process = multiprocessing.Process(
        target=tx2_query_module, args=(conn_params, locked_barrier, done_barrier, result_queue)
    )

    try:
        tx1_process.start()
        tx2_process.start()

        tx2_process.join(timeout=15)
        tx1_process.join(timeout=15)

        assert not tx2_process.is_alive(), "tx2 worker did not finish before timeout"
        assert not tx1_process.is_alive(), "tx1 worker did not finish before timeout"
        assert tx1_process.exitcode == 0, f"tx1 worker failed with exit code {tx1_process.exitcode}"
        assert tx2_process.exitcode == 0, f"tx2 worker failed with exit code {tx2_process.exitcode}"

        try:
            outcome = result_queue.get(timeout=2)
        except queue.Empty as exc:
            raise AssertionError("tx2 worker did not report a transaction outcome") from exc

        rows = outcome["rows"]
        db_error = outcome["db_error"]
        wrapped_conflict = bool(rows) and rows[0][0] is False and bool(rows[0][1])
        commit_conflict = db_error is not None
        assert wrapped_conflict or commit_conflict, f"Expected serialization conflict in tx2, got {outcome}"

        diagnostics = " ".join(
            part.lower() for part in (rows[0][1] if wrapped_conflict else "", db_error or "") if part
        )
        assert (
            "serializ" in diagnostics or "conflict" in diagnostics
        ), f"Expected serialization/conflict diagnostic in tx2, got {outcome}"
    finally:
        for proc in (tx2_process, tx1_process):
            if proc.is_alive():
                proc.terminate()
                proc.join(timeout=5)
                if proc.is_alive():
                    proc.kill()
                    proc.join(timeout=5)
        result_queue.close()

    # Check server is still running.
    execute_and_fetch_all(cleanup_cursor, "MATCH (n:TestNode) DELETE n")


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-rA"]))
