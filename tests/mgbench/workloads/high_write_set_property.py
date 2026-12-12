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

from constants import GraphVendors
from workloads.base import Workload


class HighWriteSetProperty(Workload):
    NAME = "high_write_set_property"
    CARDINALITY = 100000

    def indexes_generator(self):
        return [
            ("CREATE INDEX ON :Node;", {}),
            ("CREATE INDEX ON :Node(prop1);", {}),
            ("CREATE INDEX ON :Node(prop2);", {}),
            ("CREATE INDEX ON :Node(prop3);", {}),
            ("CREATE INDEX ON :Node(prop4);", {}),
            ("CREATE INDEX ON :Node(prop5);", {}),
            ("CREATE INDEX ON :Node(prop6);", {}),
            ("CREATE INDEX ON :Node(prop7);", {}),
            ("CREATE INDEX ON :Node(prop8);", {}),
            ("CREATE INDEX ON :Node(prop9);", {}),
            ("CREATE INDEX ON :Node(prop10);", {}),
            ("CREATE INDEX ON :Node(prop11);", {}),
            ("CREATE INDEX ON :Node(prop12);", {}),
            ("CREATE INDEX ON :Node(prop13);", {}),
            ("CREATE INDEX ON :Node(prop14);", {}),
            ("CREATE INDEX ON :Node(prop15);", {}),
            ("CREATE INDEX ON :Node(prop16);", {}),
            ("CREATE INDEX ON :Node(prop17);", {}),
            ("CREATE INDEX ON :Node(prop18);", {}),
            ("CREATE INDEX ON :Node(prop19);", {}),
            ("CREATE INDEX ON :Node(prop20);", {}),
        ]

    def dataset_generator(self):
        queries = []
        for i in range(0, HighWriteSetProperty.CARDINALITY):
            queries.append(
                (
                    """CREATE
(:Node {prop1: $id, prop2: $id + 1, prop3: $id + 2,
prop4: $id + 3, prop5: $id + 4, prop6: $id + 5, prop7: $id + 6, prop8: $id + 7,
prop9: $id + 8, prop10: $id + 9, prop11: $id + 10, prop12: $id + 11, prop13: $id + 12,
prop14: $id + 13, prop15: $id + 14, prop16: $id + 15, prop17: $id + 16, prop18: $id + 17,
prop19: $id + 18, prop20: $id + 19});
""",
                    {"id": i},
                )
            )

        return queries

    def benchmark__test__write_20_attributes_set_property(self):
        match self._vendor:
            case GraphVendors.MEMGRAPH:
                return (
                    "MATCH (n:Node) WITH n, n.prop1 AS p1 SET n.prop1 = n.prop2, n.prop2 = n.prop3, n.prop3 = n.prop4, n.prop4 = n.prop5, n.prop5 = n.prop6, n.prop6 = n.prop7, n.prop7 = n.prop8, n.prop8 = n.prop9, n.prop9 = n.prop10, n.prop10 = n.prop11, n.prop11 = n.prop12, n.prop12 = n.prop13, n.prop13 = n.prop14, n.prop14 = n.prop15, n.prop15 = n.prop16, n.prop16 = n.prop17, n.prop17 = n.prop18, n.prop18 = n.prop19, n.prop19 = n.prop20, n.prop20 = p1;",
                    {},
                )
            case _:
                raise Exception(f"Unknown vendor {self._vendor}")

    def benchmark__test__write_20_attributes_set_properties(self):
        match self._vendor:
            case GraphVendors.MEMGRAPH:
                return (
                    "MATCH (n:Node) SET n += {prop1: n.prop2, prop2: n.prop3, prop3: n.prop4, prop4: n.prop5, prop5: n.prop6, prop6: n.prop7, prop7: n.prop8, prop8: n.prop9, prop9: n.prop10, prop10: n.prop11, prop11: n.prop12, prop12: n.prop13, prop13: n.prop14, prop14: n.prop15, prop15: n.prop16, prop16: n.prop17, prop17: n.prop18, prop18: n.prop19, prop19: n.prop20, prop20: n.prop1};",
                    {},
                )
            case _:
                raise Exception(f"Unknown vendor {self._vendor}")
