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

import os
import time
import typing

import mgclient


def has_main(data):
    return any("main" in entry for entry in data)


def has_leader(data):
    return any("leader" in entry for entry in data)


def get_data_path(file: str, test: str):
    """
    Data is stored in high_availability folder.
    """
    return f"high_availability/{file}/{test}"


def get_logs_path(file: str, test: str):
    """
    Logs are stored in high_availability folder.
    """
    return f"high_availability/{file}/{test}"


# Elapse time is the last element in results hence such slicing works.
def ignore_elapsed_time_from_results(results: typing.List[tuple]) -> typing.List[tuple]:
    return [result[:-1] for result in results]


def corrupt_snapshots(tenant_directory):
    """Corrupt the data (vertex/edge/index) region of every snapshot under `tenant_directory`
    while preserving the offsets block at the start and the metadata section at the end. This keeps
    the file readable by ReadSnapshotInfo (so it is selected for recovery) but makes LoadSnapshot
    fail, which is the path that yields a broken database. Mirrors the helper in
    tests/e2e/durability/common.py."""
    snapshot_dir = os.path.join(tenant_directory, "snapshots")
    files = [
        os.path.join(snapshot_dir, f) for f in os.listdir(snapshot_dir) if os.path.isfile(os.path.join(snapshot_dir, f))
    ]
    assert files, f"Expected at least one snapshot to corrupt under {snapshot_dir}"
    head_keep = 1024  # magic + version + SECTION_OFFSETS
    tail_keep = 4096  # SECTION_METADATA (uuid/epoch/counts) lives near the end
    for path in files:
        size = os.path.getsize(path)
        start = min(head_keep, size)
        end = max(start, size - tail_keep)
        assert end > start, f"Snapshot {path} too small ({size} bytes) to corrupt safely"
        with open(path, "r+b") as fh:
            fh.seek(start)
            fh.write(b"\xff" * (end - start))
    return files


def count_files(directory):
    return len([name for name in os.listdir(directory) if os.path.isfile(os.path.join(directory, name))])


def list_directory_contents(directory):
    return os.listdir(directory)


def wait_until_main_writeable(cursor, query):
    """
    After becoming main, the instance can be in non-writeable state at the beginning. Therefore, we try
    to execute the query and if succeeded, we return immediately. If an exception occurs, there are 3 possible situations.
    If the error message is that write query is forbidden on the main, then we will try once again execute the query.
    If not, we assert false and crash the program.

    A SYNC replica that cannot be reached does not fail the query: the transaction commits on the main and the
    failure is reported as a notification instead.
    """
    while True:
        try:
            execute_and_fetch_all(cursor, query)
            break
        except Exception as e:
            if "Write queries currently forbidden on the main instance" in str(e):
                continue
            print(f"Unexpected error occurred: {str(e)}")
            assert False


def show_instances(cursor):
    """
    Accepts a cursor and returns a list of all instances using the `SHOW INSTANCES` query.
    """
    return sorted(ignore_elapsed_time_from_results(list(execute_and_fetch_all(cursor, "SHOW INSTANCES;"))))


def show_replicas(cursor):
    """
    Accepts a cursor and returns a list of all replicas using the `SHOW REPLICAS` query.
    """
    return sorted(list(execute_and_fetch_all(cursor, "SHOW REPLICAS;")))


def get_vertex_count(cursor):
    """
    Accepts a cursor and returns a count of vertices.
    """
    return execute_and_fetch_all(cursor, "MATCH (n) RETURN count(n)")[0][0]


def show_routing_table(cursor):
    """
    Accepts a cursor to a coordinator and returns the routing table as a {role: servers} dict using the
    `SHOW ROUTING TABLE` query. Servers are sorted because their order inside a role is not part of the contract.
    """
    return {role: sorted(servers) for role, servers in execute_and_fetch_all(cursor, "SHOW ROUTING TABLE;")}


def show_replication_role(cursor):
    """
    Accepts a cursor and returns the replication role.
    """
    return sorted(list(execute_and_fetch_all(cursor, "SHOW REPLICATION ROLE;")))


def execute_and_fetch_all(cursor: mgclient.Cursor, query: str, params: dict = {}) -> typing.List[tuple]:
    cursor.execute(query, params)
    return cursor.fetchall()


def connect(**kwargs) -> mgclient.Connection:
    connection = mgclient.connect(**kwargs)
    connection.autocommit = True
    return connection


def safe_execute(function, *args):
    try:
        function(*args)
    except Exception:
        pass


def find_instance_and_assert_instances(
    instance_role: str, num_coordinators: int = 3, coord_ids_to_skip_validation=None, wait_period=10
):
    if coord_ids_to_skip_validation is None:
        coord_ids_to_skip_validation = set()

    start_time = time.time()

    def find_instances():
        per_coordinator = {}
        for i in range(0, num_coordinators):
            coord_id = i + 1
            if coord_id in coord_ids_to_skip_validation:
                continue
            coord_cursor = connect(host="localhost", port=7690 + i).cursor()

            def show_instances():
                return ignore_elapsed_time_from_results(
                    sorted(list(execute_and_fetch_all(coord_cursor, "SHOW INSTANCES;")))
                )

            instances = show_instances()
            per_coordinator[coord_id] = [
                instance[0] for instance in instances if instance[-1] == instance_role and instance[-2] == "up"
            ]

        return per_coordinator

    def all_coordinators_agree(per_coordinator):
        if not per_coordinator:
            return False
        if any(len(matches) != 1 for matches in per_coordinator.values()):
            return False
        return len({matches[0] for matches in per_coordinator.values()}) == 1

    per_coordinator = find_instances()
    while not all_coordinators_agree(per_coordinator) and time.time() - start_time <= wait_period:
        time.sleep(0.5)
        per_coordinator = find_instances()

    assert (
        per_coordinator
    ), f"No coordinators checked for {instance_role}, num_coordinators: {num_coordinators}, coord_ids_to_skip_validation: {coord_ids_to_skip_validation}"

    for coord_id, matches in per_coordinator.items():
        assert (
            len(matches) == 1
        ), f"Coordinator {coord_id} reported {len(matches)} up {instance_role}s ({matches}), expected exactly 1; all coordinators: {per_coordinator}"

    reported = {coord_id: matches[0] for coord_id, matches in per_coordinator.items()}
    unique_instances = set(reported.values())
    assert len(unique_instances) == 1, f"{instance_role}s are not the same across coordinators: {reported}"

    instance = next(iter(unique_instances))
    assert instance is not None and instance != "", f"{instance_role} not found"
    return instance


def update_tuple_value(
    list_tuples: typing.List, searching_key: str, searching_index: int, index_in_tuple_value: int, new_value: str
):
    def find_tuple():
        for i, tuple_obj in enumerate(list_tuples):
            if tuple_obj[searching_index] != searching_key:
                continue
            return i
        return None

    index_tuple = find_tuple()
    assert index_tuple is not None, "Tuple not found"

    tuple_obj = list_tuples[index_tuple]
    tuple_obj_list = list(tuple_obj)
    tuple_obj_list[index_in_tuple_value] = new_value
    list_tuples[index_tuple] = tuple(tuple_obj_list)

    return list_tuples
