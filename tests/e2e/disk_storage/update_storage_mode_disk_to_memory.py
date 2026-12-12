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


def test_forbid_switching_from_disk_to_memory(connect):
    cursor = connect.cursor()
    execute_and_fetch_all(cursor, "STORAGE MODE ON_DISK_TRANSACTIONAL")
    with pytest.raises(
        mgclient.DatabaseError,
        match="cannot switch from the on-disk storage mode to an in-memory storage mode",
    ):
        execute_and_fetch_all(cursor, "STORAGE MODE IN_MEMORY_TRANSACTIONAL")
    storage_info = dict(execute_and_fetch_all(cursor, "SHOW STORAGE INFO ON CURRENT DATABASE"))
    assert storage_info["storage_mode"] == "ON_DISK_TRANSACTIONAL"


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-rA"]))
