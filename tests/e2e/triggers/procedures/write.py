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

import mgp


@mgp.write_proc
def create_vertex(ctx: mgp.ProcCtx, id: mgp.Any) -> mgp.Record(v=mgp.Any):
    v = None
    try:
        v = ctx.graph.create_vertex()
        v.properties.set("id", id)
        v.properties.set("tbd", 0)
    except RuntimeError as e:
        return mgp.Record(v=str(e))
    return mgp.Record(v=v)


@mgp.write_proc
def delete_vertex(ctx: mgp.ProcCtx, v: mgp.Any):
    ctx.graph.delete_vertex(v)


@mgp.write_proc
def detach_delete_vertex(ctx: mgp.ProcCtx, v: mgp.Any):
    ctx.graph.detach_delete_vertex(v)


@mgp.write_proc
def create_edge(
    ctx: mgp.ProcCtx, from_vertex: mgp.Vertex, to_vertex: mgp.Vertex, edge_type: str
) -> mgp.Record(e=mgp.Any):
    e = None
    try:
        e = ctx.graph.create_edge(from_vertex, to_vertex, mgp.EdgeType(edge_type))
        e.properties.set("id", 1)
        e.properties.set("tbd", 0)
    except RuntimeError as ex:
        return mgp.Record(e=str(ex))
    return mgp.Record(e=e)


@mgp.write_proc
def delete_edge(ctx: mgp.ProcCtx, edge: mgp.Edge):
    ctx.graph.delete_edge(edge)


@mgp.write_proc
def set_property(ctx: mgp.ProcCtx, object: mgp.Any):
    object.properties.set("id", 2)


@mgp.write_proc
def remove_property(ctx: mgp.ProcCtx, object: mgp.Any):
    object.properties.set("tbd", None)


@mgp.write_proc
def add_label(ctx: mgp.ProcCtx, object: mgp.Any, name: str) -> mgp.Record(o=mgp.Any):
    object.add_label(name)
    return mgp.Record(o=object)


@mgp.write_proc
def remove_label(ctx: mgp.ProcCtx, object: mgp.Any, name: str) -> mgp.Record(o=mgp.Any):
    object.remove_label(name)
    return mgp.Record(o=object)


@mgp.write_proc
def access_deleted(ctx: mgp.ProcCtx, event: mgp.Any) -> mgp.Record(status=bool):
    def process_vertex(vertex: mgp.Vertex) -> None:
        for label in vertex.labels:
            assert label
        for prop in vertex.properties:
            assert prop

    def process_edge(edge: mgp.Edge) -> None:
        assert edge.type and edge.type.name
        for prop in edge.properties:
            assert prop

    if isinstance(event, dict):
        events = [event]
    elif isinstance(event, (list, tuple)):
        events = list(event)
    else:
        return mgp.Record(status=False)

    if not events:
        return mgp.Record(status=False)

    for item in events:
        if not isinstance(item, dict) or "event_type" not in item:
            return mgp.Record(status=False)
        event_type = item["event_type"]
        if event_type == "deleted_vertex":
            process_vertex(item["vertex"])
        elif event_type == "deleted_edge":
            edge = item["edge"]
            process_edge(edge)
            process_vertex(edge.from_vertex)
            process_vertex(edge.to_vertex)
        else:
            return mgp.Record(status=False)
    return mgp.Record(status=True)
