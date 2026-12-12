import sys
import threading
import typing

import mgclient
import pytest


def execute_and_fetch_all(cursor: mgclient.Cursor, query: str, params: dict = {}) -> typing.List[tuple]:
    cursor.execute(query, params)
    return cursor.fetchall()


class SyncState:
    def __init__(self):
        self.cond = threading.Condition()
        self.step = 0
        self.errors = []

    def advance(self):
        with self.cond:
            self.step += 1
            self.cond.notify_all()
            return self.step

    def wait_until(self, wanted_step):
        with self.cond:
            self.cond.wait_for(lambda: self.step >= wanted_step or bool(self.errors))
            return not self.errors

    def fail(self, exc):
        with self.cond:
            self.errors.append(exc)
            self.cond.notify_all()


def client_success(sync: SyncState):
    connection = None
    try:
        connection = mgclient.connect(host="localhost", port=7687)
        connection.autocommit = False
        cursor = connection.cursor()

        execute_and_fetch_all(cursor, "MATCH (n1:N1) DELETE n1;")
        sync.advance()  # 1
        if not sync.wait_until(2):
            return

        connection.commit()
        sync.advance()  # 3
    except BaseException as exc:
        sync.fail(exc)
    finally:
        if connection is not None:
            connection.close()


def client_fail(sync: SyncState):
    connection = None
    try:
        connection = mgclient.connect(host="localhost", port=7687)
        connection.autocommit = False
        cursor = connection.cursor()

        if not sync.wait_until(1):
            return
        execute_and_fetch_all(cursor, "MATCH (n1:N1), (n2:N2) CREATE (n1)-[:R]->(n2);")
        sync.advance()  # 2

        if not sync.wait_until(3):
            return
        with pytest.raises(mgclient.DatabaseError):
            connection.commit()  # this should fail
    except BaseException as exc:
        sync.fail(exc)
    finally:
        if connection is not None:
            connection.close()


def test_concurrent_write():
    connection = mgclient.connect(host="localhost", port=7687)
    connection.autocommit = True
    cursor = connection.cursor()

    execute_and_fetch_all(cursor, "MATCH (n) DETACH DELETE n;")
    execute_and_fetch_all(cursor, "CREATE (:N1), (:N2);")

    sync = SyncState()
    t1 = threading.Thread(target=client_success, args=(sync,))
    t2 = threading.Thread(target=client_fail, args=(sync,))

    t1.start()
    t2.start()

    t1.join()
    t2.join()

    if sync.errors:
        raise sync.errors[0]

    assert execute_and_fetch_all(cursor, "MATCH (n:N1) RETURN inDegree(n);") == []
    assert execute_and_fetch_all(cursor, "MATCH (n:N1) RETURN outDegree(n);") == []
    assert execute_and_fetch_all(cursor, "MATCH (n:N2) RETURN inDegree(n);")[0][0] == 0
    assert execute_and_fetch_all(cursor, "MATCH (n:N2) RETURN outDegree(n);")[0][0] == 0


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-rA"]))
