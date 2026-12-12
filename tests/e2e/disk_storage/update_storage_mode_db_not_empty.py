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


def test_forbid_switching_from_memory_to_disk_when_database_is_not_empty(connect):
    cursor = connect.cursor()
    execute_and_fetch_all(cursor, "CREATE (:DiskLabel {id: 1})")
    try:
        with pytest.raises(
            mgclient.DatabaseError,
            match="cannot switch from an in-memory storage mode to the on-disk storage mode when the database contains data",
        ):
            execute_and_fetch_all(cursor, "STORAGE MODE ON_DISK_TRANSACTIONAL")
        storage_info = dict(execute_and_fetch_all(cursor, "SHOW STORAGE INFO ON CURRENT DATABASE"))
        assert storage_info["storage_mode"] == "IN_MEMORY_TRANSACTIONAL"
    finally:
        execute_and_fetch_all(cursor, "MATCH (n) DETACH DELETE n")
        execute_and_fetch_all(cursor, "FREE MEMORY")  # to enforce garbage collection


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-rA"]))
