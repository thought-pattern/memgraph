import multiprocessing

import mgclient
import pytest


def inner(query, number_of_executions, expected_ids=None):
    connection = mgclient.connect(host="127.0.0.1", port=7687)
    connection.autocommit = True
    cursor = connection.cursor()
    try:
        for _ in range(number_of_executions):
            cursor.execute(query)
            rows = cursor.fetchall()
            if expected_ids is not None:
                assert len(rows) == len(expected_ids), f"Expected {len(expected_ids)} rows, got {len(rows)}"
                returned_ids = sorted(row[0].properties["id"] for row in rows)
                assert returned_ids == expected_ids, f"Expected node ids {expected_ids}, got {returned_ids}"
    finally:
        connection.close()


class MemgraphClient:
    def __init__(self):
        self.query_list = []

    def initialize_to_execute(self, query: str, number_of_executions, expected_ids=None):
        self.query_list.append((query, number_of_executions, expected_ids))

    def execute_queries(self):
        num_processes = len(self.query_list)
        with multiprocessing.Pool(processes=num_processes) as pool:
            pool.starmap(inner, self.query_list)

        return True


@pytest.fixture
def client() -> MemgraphClient:
    return MemgraphClient()
