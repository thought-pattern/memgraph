# Copyright 2026 Memgraph Ltd.
#
# Use of this software is governed by the Business Source License
# included in the file licenses/BSL.txt; by using this file, you agree to be bound by the terms of the Business Source
# License, and you may not use this file except in compliance with the Business Source License.
#
# As of the Change Date specified in that file, in accordance with
# the Business Source License, use of this software will be governed
# by the Apache License, Version 2.0, included in the file
# licenses/APL.txt.

"""
Stress regression test for the InMemoryStorage::SetStorageMode double-unlock fix: it used to
hand FreeMemory() a second std::unique_lock adopting main_lock_, causing a double-unlock that
broke UNIQUE/SHARED mutual exclusion. Hammers the observable symptom (not the mechanism): flip
storage mode in a loop while other connections read/write, and confirm the server survives
without crashing, hanging, or erroring.
"""

import multiprocessing
import queue
import sys
import time

from common import connect, execute_and_fetch_all
import mgclient
import pytest

DURATION_SECONDS = 5
NUM_WRITERS = 4
NUM_READERS = 4
JOIN_TIMEOUT_SECONDS = 60
REAP_TIMEOUT_SECONDS = 5


def _flip_storage_mode(stop_event, error_queue) -> None:
    connection = mgclient.connect(host="localhost", port=7687)
    connection.autocommit = True
    cursor = connection.cursor()
    try:
        while not stop_event.is_set():
            execute_and_fetch_all(cursor, "STORAGE MODE IN_MEMORY_ANALYTICAL;")
            execute_and_fetch_all(cursor, "STORAGE MODE IN_MEMORY_TRANSACTIONAL;")
    except Exception as exc:  # noqa: BLE001 - any exception here is itself the failure signal
        error_queue.put(("storage-mode-flipper", repr(exc)))
    finally:
        connection.close()


def _hammer_writes(worker_id: int, stop_event, error_queue) -> None:
    connection = mgclient.connect(host="localhost", port=7687)
    connection.autocommit = True
    cursor = connection.cursor()
    try:
        while not stop_event.is_set():
            execute_and_fetch_all(cursor, f"CREATE (:StorageModeStress {{writer: {worker_id}}})")
    except Exception as exc:  # noqa: BLE001
        error_queue.put((f"writer-{worker_id}", repr(exc)))
    finally:
        connection.close()


def _hammer_reads(worker_id: int, stop_event, error_queue) -> None:
    connection = mgclient.connect(host="localhost", port=7687)
    connection.autocommit = True
    cursor = connection.cursor()
    try:
        while not stop_event.is_set():
            execute_and_fetch_all(cursor, "MATCH (n:StorageModeStress) RETURN count(n)")
    except Exception as exc:  # noqa: BLE001
        error_queue.put((f"reader-{worker_id}", repr(exc)))
    finally:
        connection.close()


def reap_workers(workers, reap_timeout: float = REAP_TIMEOUT_SECONDS) -> None:
    started = [proc for proc in workers if proc.pid is not None]
    for proc in started:
        if proc.is_alive():
            proc.terminate()

    deadline = time.monotonic() + reap_timeout
    for proc in started:
        if proc.is_alive():
            proc.join(timeout=max(0.0, deadline - time.monotonic()))

    for proc in started:
        if proc.is_alive():
            proc.kill()
            proc.join()


def test_storage_mode_flip_under_concurrent_load(connect):
    """Flip storage mode under concurrent read/write load; assert no crash/hang/error.

    The symptom is a race, not deterministic, so this only meaningfully proves the fix on the
    post-fix binary. A hang (stalled worker past JOIN_TIMEOUT_SECONDS) counts as failure just
    like a raised exception -- broken mutual exclusion can manifest as either.
    """
    stop_event = multiprocessing.Event()
    error_queue = multiprocessing.Queue()
    workers = [
        multiprocessing.Process(target=_flip_storage_mode, args=(stop_event, error_queue), name="storage-mode-flipper"),
        *[
            multiprocessing.Process(target=_hammer_writes, args=(i, stop_event, error_queue), name=f"writer-{i}")
            for i in range(NUM_WRITERS)
        ],
        *[
            multiprocessing.Process(target=_hammer_reads, args=(i, stop_event, error_queue), name=f"reader-{i}")
            for i in range(NUM_READERS)
        ],
    ]

    stalled = []
    errors = []
    try:
        for proc in workers:
            proc.start()

        time.sleep(DURATION_SECONDS)
        stop_event.set()

        deadline = time.monotonic() + JOIN_TIMEOUT_SECONDS
        for proc in workers:
            proc.join(timeout=max(0.0, deadline - time.monotonic()))

        stalled = [proc.name for proc in workers if proc.is_alive()]
    finally:
        stop_event.set()
        reap_workers(workers)
        while True:
            try:
                errors.append(error_queue.get_nowait())
            except queue.Empty:
                break
        error_queue.close()
        error_queue.cancel_join_thread()

    assert not stalled, f"Workers stalled past {JOIN_TIMEOUT_SECONDS}s after stop_event: {stalled}"
    assert not errors, f"Concurrent storage-mode flips produced unexpected errors: {errors}"
    failed_workers = [(proc.name, proc.exitcode) for proc in workers if proc.exitcode != 0]
    assert not failed_workers, f"Concurrent storage-mode workers exited abnormally: {failed_workers}"

    # Final connectivity check: the server must still be alive and responsive.
    cursor = connect.cursor()
    execute_and_fetch_all(cursor, "STORAGE MODE IN_MEMORY_TRANSACTIONAL;")
    result = execute_and_fetch_all(cursor, "RETURN 1")
    assert result == [(1,)]


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-rA"]))
