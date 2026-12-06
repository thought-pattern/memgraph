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
import pytest


def check_storage_info(cursor, expected_values):
    cursor.execute("SHOW STORAGE INFO ON CURRENT DATABASE")
    config = {conf[0]: conf[1] for conf in cursor.fetchall()}

    for conf_name, expected_value in expected_values.items():
        assert conf_name in config, f"Missing expected storage info field: {conf_name}"
        assert expected_value == config[conf_name]


def test_analytical_mode_objects_are_actually_deleted_when_asked(connect):
    """Tests objects are actually freed when deleted in analytical mode."""

    expected_values = {
        "vertex_count": 0,
    }

    cursor = connect.cursor()
    check_storage_info(cursor, expected_values)

    cursor.execute("STORAGE MODE IN_MEMORY_ANALYTICAL;")
    cursor.execute("MERGE (n) DELETE n;")
    cursor.execute("FREE MEMORY;")

    check_storage_info(cursor, expected_values)


def test_analytical_mode_objects_are_actually_deleted_when_storage_mode_changes(connect):
    """Tests objects are actually freed when deleted in analytical mode."""

    expected_values = {
        "vertex_count": 0,
    }

    cursor = connect.cursor()
    check_storage_info(cursor, expected_values)

    cursor.execute("STORAGE MODE IN_MEMORY_ANALYTICAL;")
    cursor.execute("MERGE (n) DELETE n;")
    cursor.execute("STORAGE MODE IN_MEMORY_TRANSACTIONAL;")

    check_storage_info(cursor, expected_values)


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-rA"]))
