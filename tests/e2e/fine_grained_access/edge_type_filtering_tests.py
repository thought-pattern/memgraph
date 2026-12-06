import sys

import common
import pytest


EDGE_1 = (("label1",), "edgeType1", ("label2",))
EDGE_2 = (("label1",), "edgeType2", ("label3",))
EDGE_3 = (("label1",), "edgeType2", ("label1", "label3"))


def edge_signatures(results):
    return sorted((tuple(sorted(n.labels)), r.type, tuple(sorted(m.labels))) for n, r, m in results)


def reset_and_prepare(admin_cursor):
    common.execute_and_fetch_all(admin_cursor, "REVOKE * ON NODES CONTAINING LABELS * FROM user;")
    common.execute_and_fetch_all(admin_cursor, "REVOKE * ON EDGES OF TYPE * FROM user;")


@pytest.mark.parametrize("switch", [False, True])
def test_all_edge_types_all_labels_granted(switch):
    admin_connection = common.connect(username="admin", password="test")
    reset_and_prepare(admin_connection.cursor())
    common.create_multi_db(admin_connection.cursor(), switch, reset_and_prepare)
    common.execute_and_fetch_all(admin_connection.cursor(), "GRANT READ ON NODES CONTAINING LABELS * TO user;")
    common.execute_and_fetch_all(admin_connection.cursor(), "GRANT READ ON EDGES OF TYPE * TO user;")
    user_connection = common.connect(username="user", password="test")

    if switch:
        common.switch_db(user_connection.cursor())
    results = common.execute_and_fetch_all(user_connection.cursor(), "MATCH (n)-[r]->(m) RETURN n,r,m;")

    assert edge_signatures(results) == sorted([EDGE_1, EDGE_2, EDGE_3])


@pytest.mark.parametrize("switch", [False, True])
def test_deny_all_edge_types_and_all_labels(switch):
    admin_connection = common.connect(username="admin", password="test")
    reset_and_prepare(admin_connection.cursor())
    common.create_multi_db(admin_connection.cursor(), switch, reset_and_prepare)
    common.execute_and_fetch_all(admin_connection.cursor(), "DENY * ON NODES CONTAINING LABELS * TO user;")
    common.execute_and_fetch_all(admin_connection.cursor(), "DENY * ON EDGES OF TYPE * TO user;")
    user_connection = common.connect(username="user", password="test")

    if switch:
        common.switch_db(user_connection.cursor())
    results = common.execute_and_fetch_all(user_connection.cursor(), "MATCH (n)-[r]->(m) RETURN n,r,m;")

    assert len(results) == 0


@pytest.mark.parametrize("switch", [False, True])
def test_revoke_all_edge_types_and_all_labels(switch):
    admin_connection = common.connect(username="admin", password="test")
    reset_and_prepare(admin_connection.cursor())
    common.create_multi_db(admin_connection.cursor(), switch, reset_and_prepare)
    common.execute_and_fetch_all(admin_connection.cursor(), "REVOKE * ON NODES CONTAINING LABELS * FROM user;")
    common.execute_and_fetch_all(admin_connection.cursor(), "REVOKE * ON EDGES OF TYPE * FROM user;")
    user_connection = common.connect(username="user", password="test")

    if switch:
        common.switch_db(user_connection.cursor())
    results = common.execute_and_fetch_all(user_connection.cursor(), "MATCH (n)-[r]->(m) RETURN n,r,m;")

    assert len(results) == 0


@pytest.mark.parametrize("switch", [False, True])
def test_deny_edge_type(switch):
    admin_connection = common.connect(username="admin", password="test")
    reset_and_prepare(admin_connection.cursor())
    common.create_multi_db(admin_connection.cursor(), switch, reset_and_prepare)
    common.execute_and_fetch_all(
        admin_connection.cursor(), "GRANT READ ON NODES CONTAINING LABELS :label1, :label2, :label3 TO user;"
    )
    common.execute_and_fetch_all(admin_connection.cursor(), "GRANT READ ON EDGES OF TYPE :edgeType2 TO user;")
    common.execute_and_fetch_all(admin_connection.cursor(), "DENY * ON EDGES OF TYPE :edgeType1 TO user;")
    user_connection = common.connect(username="user", password="test")

    if switch:
        common.switch_db(user_connection.cursor())
    results = common.execute_and_fetch_all(user_connection.cursor(), "MATCH (n)-[r]->(m) RETURN n,r,m;")

    assert edge_signatures(results) == sorted([EDGE_2, EDGE_3])


@pytest.mark.parametrize("switch", [False, True])
def test_denied_node_label(switch):
    admin_connection = common.connect(username="admin", password="test")
    reset_and_prepare(admin_connection.cursor())
    common.create_multi_db(admin_connection.cursor(), switch, reset_and_prepare)
    common.execute_and_fetch_all(
        admin_connection.cursor(), "GRANT READ ON NODES CONTAINING LABELS :label1, :label3 TO user;"
    )
    common.execute_and_fetch_all(
        admin_connection.cursor(), "GRANT READ ON EDGES OF TYPE :edgeType1, READ ON EDGES OF TYPE :edgeType2 TO user;"
    )
    common.execute_and_fetch_all(admin_connection.cursor(), "DENY * ON NODES CONTAINING LABELS :label2 TO user;")
    user_connection = common.connect(username="user", password="test")

    if switch:
        common.switch_db(user_connection.cursor())
    results = common.execute_and_fetch_all(user_connection.cursor(), "MATCH (n)-[r]->(m) RETURN n,r,m;")

    assert edge_signatures(results) == sorted([EDGE_2, EDGE_3])


@pytest.mark.parametrize("switch", [False, True])
def test_denied_one_of_node_label(switch):
    admin_connection = common.connect(username="admin", password="test")
    reset_and_prepare(admin_connection.cursor())
    common.create_multi_db(admin_connection.cursor(), switch, reset_and_prepare)
    common.execute_and_fetch_all(
        admin_connection.cursor(), "GRANT READ ON NODES CONTAINING LABELS :label1, :label2 TO user;"
    )
    common.execute_and_fetch_all(
        admin_connection.cursor(), "GRANT READ ON EDGES OF TYPE :edgeType1, READ ON EDGES OF TYPE :edgeType2 TO user;"
    )
    common.execute_and_fetch_all(admin_connection.cursor(), "DENY * ON NODES CONTAINING LABELS :label3 TO user;")
    user_connection = common.connect(username="user", password="test")

    if switch:
        common.switch_db(user_connection.cursor())
    results = common.execute_and_fetch_all(user_connection.cursor(), "MATCH (n)-[r]->(m) RETURN n,r,m;")

    assert edge_signatures(results) == [EDGE_1]


@pytest.mark.parametrize("switch", [False, True])
def test_revoke_all_labels(switch):
    admin_connection = common.connect(username="admin", password="test")
    reset_and_prepare(admin_connection.cursor())
    common.create_multi_db(admin_connection.cursor(), switch, reset_and_prepare)
    common.execute_and_fetch_all(admin_connection.cursor(), "GRANT READ ON NODES CONTAINING LABELS * TO user;")
    common.execute_and_fetch_all(admin_connection.cursor(), "GRANT READ ON EDGES OF TYPE * TO user;")

    user_connection = common.connect(username="user", password="test")
    if switch:
        common.switch_db(user_connection.cursor())
    before = common.execute_and_fetch_all(user_connection.cursor(), "MATCH (n)-[r]->(m) RETURN n,r,m;")
    assert edge_signatures(before) == sorted([EDGE_1, EDGE_2, EDGE_3])

    common.execute_and_fetch_all(admin_connection.cursor(), "REVOKE * ON NODES CONTAINING LABELS * FROM user;")
    user_connection = common.connect(username="user", password="test")
    if switch:
        common.switch_db(user_connection.cursor())
    results = common.execute_and_fetch_all(user_connection.cursor(), "MATCH (n)-[r]->(m) RETURN n,r,m;")

    assert len(results) == 0


@pytest.mark.parametrize("switch", [False, True])
def test_revoke_all_edge_types(switch):
    admin_connection = common.connect(username="admin", password="test")
    reset_and_prepare(admin_connection.cursor())
    common.create_multi_db(admin_connection.cursor(), switch, reset_and_prepare)
    common.execute_and_fetch_all(admin_connection.cursor(), "GRANT READ ON NODES CONTAINING LABELS * TO user;")
    common.execute_and_fetch_all(admin_connection.cursor(), "GRANT READ ON EDGES OF TYPE * TO user;")

    user_connection = common.connect(username="user", password="test")
    if switch:
        common.switch_db(user_connection.cursor())
    before = common.execute_and_fetch_all(user_connection.cursor(), "MATCH (n)-[r]->(m) RETURN n,r,m;")
    assert edge_signatures(before) == sorted([EDGE_1, EDGE_2, EDGE_3])

    common.execute_and_fetch_all(admin_connection.cursor(), "REVOKE * ON EDGES OF TYPE * FROM user;")
    user_connection = common.connect(username="user", password="test")
    if switch:
        common.switch_db(user_connection.cursor())
    results = common.execute_and_fetch_all(user_connection.cursor(), "MATCH (n)-[r]->(m) RETURN n,r,m;")

    assert len(results) == 0


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-rA"]))
