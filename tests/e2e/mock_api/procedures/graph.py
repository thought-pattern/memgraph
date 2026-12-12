import mgp
import mgp_mock
import test_utils


@mgp.write_proc
def compare_apis(ctx: mgp.ProcCtx) -> mgp.Record(results_dict=mgp.Map):
    VERTEX_ID = 6

    mock_ctx = test_utils.get_mock_proc_ctx(is_write=True)
    results = dict()

    results["is_valid"] = test_utils.all_equal(
        ctx.graph.is_valid(),
        mock_ctx.graph.is_valid(),
        True,
    )

    results["get_vertex_by_id"] = test_utils.all_equal(
        test_utils.get_vertex(ctx, permanent_id=VERTEX_ID).properties["permanent_id"],
        mock_ctx.graph.get_vertex_by_id(VERTEX_ID).properties["permanent_id"],
        VERTEX_ID,
    )

    results["vertices"] = test_utils.all_equal(
        len(ctx.graph.vertices),
        len(mock_ctx.graph.vertices),
        27,
    )

    results["is_mutable"] = test_utils.all_equal(
        ctx.graph.is_mutable(),
        mock_ctx.graph.is_mutable(),
        True,
    )

    new_vertex = ctx.graph.create_vertex()
    new_vertex_id = new_vertex.id
    new_mock_vertex = mock_ctx.graph.create_vertex()
    new_mock_vertex_id = new_mock_vertex.id
    results["create_vertex"] = test_utils.all_equal(
        new_vertex_id in [v.id for v in ctx.graph.vertices],
        new_mock_vertex_id in [v.id for v in mock_ctx.graph.vertices],
        True,
    )

    ctx.graph.delete_vertex(new_vertex)
    mock_ctx.graph.delete_vertex(new_mock_vertex)
    results["delete_vertex"] = test_utils.all_equal(
        new_vertex_id not in [v.id for v in ctx.graph.vertices],
        new_mock_vertex_id not in [v.id for v in mock_ctx.graph.vertices],
        True,
    )

    MAX_EDGE_ID = 37

    START_ID = 10
    END1_ID = 13
    END2_ID = 14
    start_vertex, end1_vertex, end2_vertex = (
        test_utils.get_vertex(ctx, permanent_id=START_ID),
        test_utils.get_vertex(ctx, permanent_id=END1_ID),
        test_utils.get_vertex(ctx, permanent_id=END2_ID),
    )
    start_mock_vertex, end1_mock_vertex, end2_mock_vertex = (
        mock_ctx.graph.get_vertex_by_id(START_ID),
        mock_ctx.graph.get_vertex_by_id(END1_ID),
        mock_ctx.graph.get_vertex_by_id(END2_ID),
    )
    EDGE_TYPE = "CONNECTED_TO"
    edge_type = mgp.EdgeType(EDGE_TYPE)
    mock_edge_type = mgp_mock.EdgeType(EDGE_TYPE)
    new_edge = ctx.graph.create_edge(start_vertex, end1_vertex, edge_type)
    new_edge_id = new_edge.id
    new_mock_edge = mock_ctx.graph.create_edge(start_mock_vertex, end1_mock_vertex, mock_edge_type)
    new_mock_edge_id = new_mock_edge.id
    results["create_edge"] = test_utils.all_equal(
        new_edge_id,
        new_mock_edge_id,
        MAX_EDGE_ID + 1,
    ) and test_utils.all_equal(
        new_edge_id in [e.id for e in start_vertex.out_edges],
        new_mock_edge_id in [e.id for e in start_mock_vertex.out_edges],
        True,
    )

    ctx.graph.delete_edge(new_edge)
    mock_ctx.graph.delete_edge(new_mock_edge)
    results["delete_edge"] = test_utils.all_equal(
        new_edge_id not in [e.id for e in start_vertex.out_edges],
        new_mock_edge_id not in [e.id for e in start_mock_vertex.out_edges],
        True,
    )

    another_edge = ctx.graph.create_edge(start_vertex, end2_vertex, edge_type)
    another_mock_edge = mock_ctx.graph.create_edge(start_mock_vertex, end2_mock_vertex, mock_edge_type)
    results["edge_id_assignment"] = test_utils.all_equal(
        another_edge.id,
        another_mock_edge.id,
        MAX_EDGE_ID + 2,
    )
    ctx.graph.delete_edge(another_edge)
    mock_ctx.graph.delete_edge(another_mock_edge)

    detach_vertex = ctx.graph.create_vertex()
    detach_neighbor = ctx.graph.create_vertex()
    detach_edge = ctx.graph.create_edge(detach_vertex, detach_neighbor, edge_type)
    detach_vertex_id = detach_vertex.id
    detach_edge_id = detach_edge.id
    ctx.graph.detach_delete_vertex(detach_vertex)

    detach_mock_vertex = mock_ctx.graph.create_vertex()
    detach_mock_neighbor = mock_ctx.graph.create_vertex()
    detach_mock_edge = mock_ctx.graph.create_edge(detach_mock_vertex, detach_mock_neighbor, mock_edge_type)
    detach_mock_vertex_id = detach_mock_vertex.id
    detach_mock_edge_id = detach_mock_edge.id
    mock_ctx.graph.detach_delete_vertex(detach_mock_vertex)

    results["detach_delete_vertex"] = test_utils.all_equal(
        detach_vertex_id not in [v.id for v in ctx.graph.vertices],
        detach_edge_id not in [e.id for e in detach_neighbor.in_edges],
        detach_mock_vertex_id not in [v.id for v in mock_ctx.graph.vertices],
        detach_mock_edge_id not in [e.id for e in detach_mock_neighbor.in_edges],
        True,
    )
    ctx.graph.delete_vertex(detach_neighbor)
    mock_ctx.graph.delete_vertex(detach_mock_neighbor)

    return mgp.Record(results_dict=results)


@mgp.read_proc
def test_read_proc_mutability(ctx: mgp.ProcCtx) -> mgp.Record(results_dict=mgp.Map):
    mock_ctx = test_utils.get_mock_proc_ctx(is_write=False)
    results = dict()

    results["is_not_mutable"] = test_utils.all_equal(
        ctx.graph.is_mutable(),
        mock_ctx.graph.is_mutable(),
        False,
    )

    return mgp.Record(results_dict=results)
