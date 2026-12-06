#!/usr/bin/env python3
# -*- coding: utf-8 -*-

# Copyright 2021 Memgraph Ltd.
#
# Use of this software is governed by the Business Source License
# included in the file licenses/BSL.txt; by using this file, you agree to be bound by the terms of the Business Source
# License, and you may not use this file except in compliance with the Business Source License.
#
# As of the Change Date specified in that file, in accordance with
# the Business Source License, use of this software will be governed
# by the Apache License, Version 2.0, included in the file
# licenses/APL.txt.

import threading

from neo4j import GraphDatabase

driver = GraphDatabase.driver("bolt://localhost:7687", auth=("", ""), encrypted=False)
session = driver.session()

node_count = 100


def add_edge_tx(tx):
    tx.run("MATCH (root:Root) CREATE (n:Node) CREATE (n)-[:TROUBLING_EDGE]->(root) RETURN root").single()


def add_edge():
    sess = driver.session()
    sess.execute_write(add_edge_tx)
    print("Transaction got through!")
    sess.close()


session.run("MATCH (n) DETACH DELETE n").consume()
print("Database cleared.")

session.run("MERGE (root:Root);").consume()
print("Root created.")

threads = [threading.Thread(target=add_edge) for _ in range(node_count - 1)]
[x.start() for x in threads]
[x.join() for x in threads]

count = session.run("MATCH (n) RETURN count(n) AS cnt").single()["cnt"]
assert count == node_count

total_edges = session.run("MATCH ()-[r]->() RETURN count(r) AS cnt").single()["cnt"]
assert total_edges == node_count - 1

imported = session.run(
    "MATCH (n:Node)-[r:TROUBLING_EDGE]->(root:Root) "
    "RETURN count(r) AS edge_cnt, count(DISTINCT n) AS node_cnt, count(DISTINCT root) AS root_cnt"
).single()
assert imported["edge_cnt"] == node_count - 1
assert imported["node_cnt"] == node_count - 1
assert imported["root_cnt"] == 1

session.close()
driver.close()

print("All ok!")
