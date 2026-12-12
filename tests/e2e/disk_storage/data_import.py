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

from common import connect, execute_and_fetch_all
import mgclient
import pytest

num_entries = 100000


def test_disk_import_fail(connect):
    cursor = connect.cursor()
    execute_and_fetch_all(cursor, "STORAGE MODE ON_DISK_TRANSACTIONAL")
    with pytest.raises(mgclient.DatabaseError, match=r"[Mm]emory limit exceeded"):
        execute_and_fetch_all(cursor, f"FOREACH (i IN range(1, {num_entries}) | CREATE (n:DiskLabel {{id: i}}));")


def test_batched_disk_import_passes(connect):
    step = num_entries // 5
    for start in range(1, num_entries + 1, step):
        end = min(start + step - 1, num_entries)
        cursor = connect.cursor()
        execute_and_fetch_all(cursor, "STORAGE MODE ON_DISK_TRANSACTIONAL")
        query = f"FOREACH (i IN range({start}, {end}) | CREATE (n:DiskLabel {{id: i}}));"
        execute_and_fetch_all(cursor, query)
        cursor.close()

    cursor = connect.cursor()
    result = execute_and_fetch_all(
        cursor, "MATCH (n:DiskLabel) RETURN count(n), count(DISTINCT n.id), min(n.id), max(n.id);"
    )
    cursor.close()
    assert result == [(num_entries, num_entries, 1, num_entries)]


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-rA"]))
