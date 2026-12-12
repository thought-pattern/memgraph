# Copyright 2025 Memgraph Ltd.
#
# Use of this software is governed by the Business Source License
# included in the file licenses/BSL.txt; by using this file, you agree to be bound by the terms of the Business Source
# License, and you may not use this file except in compliance with the Business Source License.
#
# As of the Change Date specified in that file, in accordance with
# the Business Source License, use of this software will be governed
# by the Apache License, Version 2.0, included in the file
# licenses/APL.txt.

# -*- coding: utf-8 -*-

import os

from behave import given
import database


def clear_graph(context):
    result = database.query("SHOW STORAGE INFO ON CURRENT DATABASE", context)
    storage_mode = next(record["value"] for record in result if record["storage info"] == "storage_mode")
    if storage_mode == "ON_DISK_TRANSACTIONAL":
        database.query("MATCH (n) DETACH DELETE n", context)
    elif storage_mode == "IN_MEMORY_TRANSACTIONAL":
        database.query("STORAGE MODE IN_MEMORY_ANALYTICAL", context)
        database.query("DROP GRAPH", context)
        database.query("STORAGE MODE IN_MEMORY_TRANSACTIONAL", context)
    else:
        database.query("DROP GRAPH", context)
    database.query("DELETE ALL PARAMETERS", context)


@given("an empty graph")
def empty_graph_step(context):
    clear_graph(context)


@given("any graph")
def any_graph_step(context):
    clear_graph(context)


@given('graph "{name}"')
def graph_name(context, name):
    create_graph(name, context)


def split_cypher_statements(content):
    """Split a Cypher fixture script into statements while preserving newlines and respecting quotes and comments."""
    q_marks = ("'", '"', "`")
    statements = []
    buf = []
    quote = None
    in_line_comment = False
    in_block_comment = False
    has_code = False
    i = 0
    length = len(content)

    while i < length:
        ch = content[i]
        next_ch = content[i + 1] if i + 1 < length else ""

        if in_line_comment:
            buf.append(ch)
            if ch == "\n":
                in_line_comment = False
            i += 1
        elif in_block_comment:
            if ch == "*" and next_ch == "/":
                buf.append("*/")
                in_block_comment = False
                i += 2
            else:
                buf.append(ch)
                i += 1
        elif quote is not None:
            if quote in ("'", '"') and ch == "\\" and i + 1 < length:
                buf.append(ch)
                buf.append(next_ch)
                i += 2
            elif quote == "`" and ch == "`" and next_ch == "`":
                buf.append("``")
                i += 2
            else:
                buf.append(ch)
                if ch == quote:
                    quote = None
                i += 1
        else:
            if ch == "/" and next_ch == "/":
                buf.append("//")
                in_line_comment = True
                i += 2
            elif ch == "/" and next_ch == "*":
                buf.append("/*")
                in_block_comment = True
                i += 2
            elif ch in q_marks:
                quote = ch
                has_code = True
                buf.append(ch)
                i += 1
            elif ch == ";":
                buf.append(ch)
                if has_code:
                    statements.append("".join(buf))
                buf = []
                has_code = False
                i += 1
            else:
                buf.append(ch)
                if not ch.isspace():
                    has_code = True
                i += 1

    if has_code:
        statements.append("".join(buf))
    return statements


def create_graph(name, context):
    """
    Function deletes everything from database and creates a new
    graph. Graph file name is an argument of function. Function
    executes queries written in a .cypher file separated by ';'
    and sets graph properties to beginning values.
    """
    clear_graph(context)
    path = os.path.join(context.config.test_directory, "graphs", name + ".cypher")

    with open(path, "r") as f:
        for statement in split_cypher_statements(f.read()):
            database.query(statement, context)
