import sys

from client import *
import pytest

query = "MATCH (n) CALL libmodule_test.node(n) YIELD node RETURN node;"
expected_ids = [1, 2, 3, 4, 5]


def test_concurrent_module_access(client):
    client.initialize_to_execute(query, 200, expected_ids)
    client.initialize_to_execute(query, 200, expected_ids)
    client.initialize_to_execute(query, 200, expected_ids)

    success = client.execute_queries()
    assert success


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-rA"]))
