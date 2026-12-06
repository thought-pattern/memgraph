from itertools import chain
from math import floor, log2
from typing import Dict, List

import mgp

from mage.max_flow.bfs_weight_min_max import BFS_find_weight_min_max


@mgp.read_proc
def get_flow(
    context: mgp.ProcCtx,
    start_v: mgp.Vertex,
    end_v: mgp.Vertex,
    edge_property: str = "weight",
) -> mgp.Record(max_flow=mgp.Number):
    """
    Calculates maximum flow of graph from paths found with method
    ford_fulkerson_capacity_scaling

    :param start_v: source vertex for outgoing flow
    :param end_v: sink vertex for ingoing flow
    :param edge_property: property of edge to be used as flow capacity

    return: number value of graph's maximum flow

    The procedure can be invoked in openCypher using the following call:
    MATCH (source {id: 0}), (sink {id: 5})
    CALL max_flow.get_flow(source, sink, "weight")
    YIELD max_flow
    RETURN max_flow
    """
    paths_and_flows = ford_fulkerson_capacity_scaling(start_v, end_v, edge_property)

    max_flow = 0
    for _, flow in paths_and_flows:
        max_flow += flow

    return mgp.Record(max_flow=max_flow)


@mgp.read_proc
def get_paths(
    context: mgp.ProcCtx,
    start_v: mgp.Vertex,
    end_v: mgp.Vertex,
    edge_property: str = "weight",
) -> mgp.Record(path=mgp.Path, flow=mgp.Number):
    """
    Returns each path and its flow used in max flow of a graph found with
    ford_fulkerson_capacity_scaling

    :param start_v: source vertex for outgoing flow
    :param end_v: sink vertex for ingoing flow
    :param edge_property: property of edge to be used as flow capacity

    return: flow paths and amounts

    The procedure can be invoked in openCypher using the following call:
    MATCH (source {id: 0}), (sink {id: 5})
    CALL max_flow.get_paths(source, sink, "weight")
    YIELD path, flow
    RETURN path, flow
    """
    paths_and_flows = ford_fulkerson_capacity_scaling(start_v, end_v, edge_property)

    return [mgp.Record(path=list_to_mgp_path(context, path), flow=flow) for path, flow in paths_and_flows]


def ford_fulkerson_capacity_scaling(
    start_v: mgp.Vertex,
    end_v: mgp.Vertex,
    edge_property: str = "weight",
) -> List:
    """
    Uses Ford-Fulkerson algorithm, with capacity scaling for augmenting path
    finding. Works for positive number weight values.

    :param start_v: source vertex for outgoing flow
    :param end_v: sink vertex for ingoing flow
    :param edge_property: property of edge to be used as flow capacity

    return: list of tuples of path and flow
    """

    if not isinstance(start_v, mgp.Vertex) or not isinstance(end_v, mgp.Vertex):
        return []

    max_weight, _ = BFS_find_weight_min_max(start_v, edge_property)

    if max_weight <= 0:
        return []

    # delta is init as largest power of 2 smaller than max_weight
    delta = 2 ** floor(log2(max_weight))

    edge_flows = dict()
    flow_edges = dict()

    while True:
        # augmenting path is a list of interchangeable
        # VertexId and EdgeId
        augmenting_path = [start_v.id]
        flow_bottleneck = DFS_path_finding(augmenting_path, start_v, end_v, edge_property, delta, edge_flows)

        if flow_bottleneck == -1:
            if delta == 0:
                break
            delta //= 2
            continue

        for i, e in enumerate(augmenting_path):
            if isinstance(e, mgp.Edge):
                if augmenting_path[i - 1] == e.from_vertex.id:
                    edge_flows[e.id] = edge_flows.get(e.id, 0) + flow_bottleneck
                    flow_edges[e.id] = e
                elif augmenting_path[i - 1] == e.to_vertex.id:
                    edge_flows[e.id] = edge_flows.get(e.id, 0) - flow_bottleneck
                else:
                    raise RuntimeError("path is not ordered correctly")

    return decompose_forward_flows(start_v, end_v, edge_flows, flow_edges)


def decompose_forward_flows(
    start_v: mgp.Vertex,
    end_v: mgp.Vertex,
    edge_flows: Dict,
    flow_edges: Dict,
) -> List:
    """Decomposes the final net forward edge flows into simple directed start_v -> end_v paths."""
    remaining_flows = {edge_id: flow for edge_id, flow in edge_flows.items() if flow > 0}
    if not remaining_flows:
        return []

    outgoing_by_vertex = {}
    for edge_id in remaining_flows:
        edge = flow_edges.get(edge_id)
        if edge is not None:
            outgoing_by_vertex.setdefault(edge.from_vertex.id, []).append(edge)

    paths_and_flows = []
    while True:
        visited = {start_v.id}
        path = [start_v.id]
        path_edges = []
        stack = [(start_v.id, iter(outgoing_by_vertex.get(start_v.id, ())))]
        found = False

        while stack:
            _, edges = stack[-1]
            advanced = False
            for edge in edges:
                flow = remaining_flows.get(edge.id, 0)
                to_id = edge.to_vertex.id
                if flow <= 0 or to_id in visited:
                    continue
                visited.add(to_id)
                path.append(edge)
                path.append(to_id)
                path_edges.append(edge)
                if to_id == end_v.id:
                    found = True
                    break
                stack.append((to_id, iter(outgoing_by_vertex.get(to_id, ()))))
                advanced = True
                break
            if found:
                break
            if not advanced:
                stack.pop()
                if stack:
                    del path[-2:]
                    path_edges.pop()

        if not found:
            break

        path_flow = min(remaining_flows.get(edge.id, 0) for edge in path_edges)
        for edge in path_edges:
            remaining_flows[edge.id] = remaining_flows.get(edge.id, 0) - path_flow
        paths_and_flows.append((path, path_flow))

    return paths_and_flows


def DFS_path_finding(
    path: List,
    start_v: mgp.Vertex,
    end_v: mgp.Vertex,
    edge_property: str,
    delta: mgp.Number,
    edge_flows: Dict,
) -> mgp.Number:
    """
    Finds augmenting path for max_flow algorithm using an explicit-stack DFS
    with minimum edge weight delta, as defined by capacity scaling.
    """
    visited = {start_v.id}
    path_capacities = []
    stack = [(start_v, chain(start_v.out_edges, start_v.in_edges))]

    while stack:
        current_v, edges = stack[-1]
        advanced = False
        for edge in edges:
            # skip edges without the flow property to allow heterogeneous graphs
            if edge_property not in edge.properties:
                continue

            if edge.from_vertex == current_v:
                to_v = edge.to_vertex
                remaining_capacity = edge.properties.get(edge_property, 0.0) - edge_flows.get(edge.id, 0)
            else:
                to_v = edge.from_vertex
                remaining_capacity = edge_flows.get(edge.id, 0)

            if to_v.id in visited or remaining_capacity <= delta:
                continue

            visited.add(to_v.id)
            path.append(edge)
            path.append(to_v.id)
            path_capacities.append(remaining_capacity)

            if to_v.id == end_v.id:
                return min(path_capacities)

            stack.append((to_v, chain(to_v.out_edges, to_v.in_edges)))
            advanced = True
            break

        if not advanced:
            stack.pop()
            if stack:
                del path[-2:]
                path_capacities.pop()

    return -1


def list_to_mgp_path(context: mgp.ProcCtx, augmenting_path: List) -> mgp.Path:
    """
    Converts a list of mgp.VertexId and mgp.EdgeId into mgp.Path

    :param augmenting_path: List of interchangeable VertexId and EdgeId

    :return: mgp.Path structure
    """
    path = mgp.Path(context.graph.get_vertex_by_id(augmenting_path[0]))
    for _, elem in enumerate(augmenting_path, start=1):
        if isinstance(elem, mgp.Edge):
            path.expand(elem)

    return path
