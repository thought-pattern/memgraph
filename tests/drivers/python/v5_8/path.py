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

from neo4j import GraphDatabase, basic_auth
from neo4j.exceptions import ClientError, TransientError
from neo4j.graph import Path


def assert_paths(rows, expected_node_sequences):
    assert len(rows) == len(expected_node_sequences), f"Expected {len(expected_node_sequences)} paths, got {len(rows)}"
    observed = set()
    for row in rows:
        assert len(row) == 1
        p = row[0]
        assert isinstance(p, Path), f"Expected neo4j.graph.Path, got {type(p)!r}"
        node_ids = tuple(node["id"] for node in p.nodes)
        for node in p.nodes:
            assert "Node" in node.labels, f"Expected Node label, got {node.labels}"
        assert len(p.relationships) == len(p.nodes) - 1
        for i, rel in enumerate(p.relationships):
            assert rel.type == "IS_CONNECTED", f"Expected IS_CONNECTED relationship, got {rel.type}"
            assert rel.start_node["id"] == node_ids[i]
            assert rel.end_node["id"] == node_ids[i + 1]
        observed.add(node_ids)
    assert observed == expected_node_sequences, f"Expected paths {expected_node_sequences}, got {observed}"


with GraphDatabase.driver("bolt://localhost:7687", auth=None, encrypted=False) as driver:
    # Setup the graph.
    with driver.session() as session:
        session.run("MATCH (n) DETACH DELETE n").consume()
        session.run(
            "CREATE (:Node{id:1})-[:IS_CONNECTED]->(:Node{id:2})-[:IS_CONNECTED]->(:Node{id:3})-[:IS_CONNECTED]->(:Node{id:4})"
        ).consume()

    # Return a path of length 2
    with driver.session() as session:
        res = session.run("MATCH p = (:Node)-[:IS_CONNECTED*..2]->(:Node) RETURN p").values()
        assert_paths(res, {(1, 2), (2, 3), (3, 4), (1, 2, 3), (2, 3, 4)})

    # Return a path of length 3
    with driver.session() as session:
        res = session.run("MATCH p = (:Node)-[:IS_CONNECTED*3]->(:Node) RETURN p").values()
        assert_paths(res, {(1, 2, 3, 4)})

    print("All ok!")
