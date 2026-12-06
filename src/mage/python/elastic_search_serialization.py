"""Utilities for elastic search serialization."""

from collections.abc import Generator
from contextlib import contextmanager
from datetime import date, datetime, time, timedelta, timezone as datetime_timezone
from itertools import batched
from json import loads as json_loads
from threading import Lock, local as thread_local

from elasticsearch import (
    Elasticsearch as elasticsearch_Elasticsearch,
    helpers as elasticsearch_helpers,
)
from elasticsearch.helpers import parallel_bulk, streaming_bulk
from mgp import (
    Any as mgp_Any,
    Edge as mgp_Edge,
    List as mgp_List,
    Logger as mgp_Logger,
    Map as mgp_Map,
    Nullable as mgp_Nullable,
    ProcCtx as mgp_ProcCtx,
    Record as mgp_Record,
    Vertex as mgp_Vertex,
    read_proc as mgp_read_proc,
)

# Elasticsearch constants
ACTION = "action"
INDEX = "index"
ID = "_id"
SOURCE = "source"
INTERNAL_SOURCE = "_source"
SETTINGS = "settings"
NUMBER_OF_SHARDS = "number_of_shards"
NUMBER_OF_REPLICAS = "number_of_replicas"
MAPPINGS = "mappings"
DYNAMIC_TEMPLATES = "dynamic_templates"
MAPPING = "mapping"
ANALYZER = "analyzer"
STRING = "string"
EVENT_TYPE = "event_type"
CREATED_VERTEX = "created_vertex"
CREATED_EDGE = "created_edge"
VERTEX = "vertex"
EDGE = "edge"
INDEX_TYPE = "index_type"
AGGREGATIONS = "aggregations"
HITS = "hits"
TOTAL = "total"
STATUS = "status"
ERROR = "error"
REINDEX_OP_TYPES = ("index", "create")

# Bulk receipt fields
ATTEMPTED = "attempted"
INDEXED = "indexed"
REJECTED = "rejected"

# Constants
MEM_TYPE = "mem_type"
MEM_STRING = "_meme_string"
MEM_NUMBER = "_meme_number"
MEM_BOOLEAN = "_meme_boolean"
MEM_DATE = "_meme_date"
MEM_LIST = "_meme_list"
MEM_OBJECT = "_meme_object"
MEM_CATEGORIES_HAS_RAW = "mem_categories_has_raw"
MEM_TYPE_HAS_RAW = "mem_type_has_raw"
MEM_CATEGORIES = "mem_categories"

# Mappings of our data types
meme_mapping: dict[type, str] = {}
meme_mapping[str] = MEM_STRING
meme_mapping[int] = MEM_NUMBER
meme_mapping[float] = MEM_NUMBER
meme_mapping[bool] = MEM_BOOLEAN
meme_mapping[datetime] = MEM_DATE
meme_mapping[date] = MEM_DATE


# Create global logger object
logger: mgp_Logger = mgp_Logger()

# Reference-counted client slots: connect binds the calling thread's slot and updates the default slot without closing
# an in-flight client while another call still holds a lease; procedures also accept per-call connection_config.
CLIENT = "client"
connection: dict[str, dict] = {}
connection_lock = Lock()
thread_client_state = thread_local()


def build_es_client(
    elastic_url: str,
    ca_certs: str = "",
    elastic_user: str = "",
    elastic_password: str = "",
) -> elasticsearch_Elasticsearch:
    options = {}
    if ca_certs:
        options["ca_certs"] = ca_certs
    if elastic_user or elastic_password:
        options["basic_auth"] = (elastic_user, elastic_password)
    return elasticsearch_Elasticsearch(hosts=elastic_url, **options)


def release_slot(slot: object) -> None:
    if not isinstance(slot, dict):
        return
    to_close = None
    with connection_lock:
        slot["refs"] = slot.get("refs", 1) - 1
        if slot["refs"] <= 0:
            to_close = slot.get("client")
    if to_close is not None:
        to_close.close()


@contextmanager
def leased_client(connection_config: mgp_Nullable[mgp_Map] = None):
    if connection_config is not None:
        cfg = dict(connection_config)
        elastic_url = cfg.get("elastic_url", "")
        if not isinstance(elastic_url, str) or not elastic_url:
            raise ValueError("connection_config must specify a non-empty 'elastic_url' string.")
        ephemeral = build_es_client(
            elastic_url=elastic_url,
            ca_certs=str(cfg.get("ca_certs", "") or ""),
            elastic_user=str(cfg.get("elastic_user", "") or ""),
            elastic_password=str(cfg.get("elastic_password", "") or ""),
        )
        try:
            yield ephemeral
        finally:
            ephemeral.close()
        return

    chosen_slot = None
    with connection_lock:
        bound_slot = getattr(thread_client_state, "slot", None)
        if bound_slot is not None and bound_slot.get("refs", 0) > 0:
            chosen_slot = bound_slot
        else:
            fallback_slot = connection.get(CLIENT)
            if fallback_slot is not None and fallback_slot.get("refs", 0) > 0:
                chosen_slot = fallback_slot
        if chosen_slot is not None:
            chosen_slot["refs"] += 1

    if chosen_slot is None:
        raise RuntimeError("Elasticsearch is not connected; call elastic_search_serialization.connect or pass connection_config.")

    try:
        yield chosen_slot["client"]
    finally:
        release_slot(chosen_slot)


def connected_client() -> elasticsearch_Elasticsearch:
    with connection_lock:
        bound_slot = getattr(thread_client_state, "slot", None)
        if bound_slot is not None and bound_slot.get("refs", 0) > 0:
            return bound_slot["client"]
        fallback_slot = connection.get(CLIENT)
        if fallback_slot is not None and fallback_slot.get("refs", 0) > 0:
            return fallback_slot["client"]
    raise RuntimeError("Elasticsearch is not connected; call elastic_search_serialization.connect first.")


# Helper method
def serialize_vertex(vertex: mgp_Vertex) -> dict[str, object]:
    """Serializes vertex to specified ElasticSearch schema.
    Args:
        vertex (mgp.Vertex): Reference to the vertex in Memgraph DB
    Returns:
        Dict[str, Any]: ElasticSearch object representation.
    """
    source = serialize_properties(vertex.properties.items())
    source[MEM_CATEGORIES] = [label.name for label in vertex.labels]
    # The bulk helpers take document identity from the top-level _id action metadata and index _source as the body,
    # so replaying the same vertex replaces its document instead of adding an automatically identified copy.
    document = {ID: f"{vertex.id}", INTERNAL_SOURCE: source}
    return document


def serialize_edge(edge: mgp_Edge) -> dict[str, object]:
    """Serializes edge to specified ElasticSearch schema.
    Args:
        edge (mgp.Edge): Reference to the edge in Memgraph DB.
    Returns:
        Dict[str, Any]: ElasticSearch object representation.
    """
    source = serialize_properties(edge.properties.items())
    source[MEM_TYPE] = edge.type.name
    document = {ID: f"{edge.from_vertex.id}-{edge.id}", INTERNAL_SOURCE: source}
    return document


def format_es_datetime(value: datetime) -> str:
    """Formats a datetime in UTC ISO-8601 with microsecond precision and a single Z suffix."""
    if value.tzinfo is not None:
        value = value.astimezone(datetime_timezone.utc)
    iso_body = value.isoformat(timespec="microseconds").removesuffix("+00:00")
    return f"{iso_body}Z"


def scalar_meme_suffix(value: object) -> str:
    if isinstance(value, bool):
        return MEM_BOOLEAN
    if isinstance(value, (int, float)):
        return MEM_NUMBER
    if isinstance(value, str):
        return MEM_STRING
    if isinstance(value, (datetime, date)):
        return MEM_DATE
    if isinstance(value, (time, timedelta)):
        return MEM_STRING
    return ""


def serialize_property_value(value: object) -> object:
    if isinstance(value, datetime):
        return format_es_datetime(value)
    if isinstance(value, (date, time)):
        return value.isoformat()
    if isinstance(value, timedelta):
        return str(value)
    if isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, (list, tuple)):
        return [serialize_property_value(item) for item in value]
    if isinstance(value, dict):
        return {str(k): serialize_property_value(v) for k, v in value.items()}
    return str(value)


def serialize_properties(properties: mgp_Any) -> dict[str, object]:
    """The method used to serialize properties of vertices and relationships.
    Args:
        properties (Dict[str, Any]]): Properties of nodes and relationships.
    Returns:
        Dict[str, Any]: Object that conforms ElasticSearch's schema.
    """
    source: dict[str, object] = {}
    for prop_key, prop_value in properties:
        if prop_value is None:
            continue
        scalar_suffix = scalar_meme_suffix(prop_value)
        if scalar_suffix:
            source[f"{prop_key}{scalar_suffix}"] = serialize_property_value(prop_value)
        elif isinstance(prop_value, (list, tuple)):
            elem_suffixes = {scalar_meme_suffix(item) for item in prop_value if item is not None}
            if prop_value and "" not in elem_suffixes and len(elem_suffixes) == 1:
                chosen_suffix = next(iter(elem_suffixes))
            else:
                chosen_suffix = MEM_LIST
            source[f"{prop_key}{chosen_suffix}"] = [serialize_property_value(item) for item in prop_value if item is not None]
        elif isinstance(prop_value, dict):
            source[f"{prop_key}{MEM_OBJECT}"] = serialize_property_value(prop_value)
        else:
            source[f"{prop_key}{MEM_STRING}"] = str(prop_value)
    return source


def triggered_vertex_documents(context_objects: list[mgp_Any]):
    """Yields vertex documents for the created-vertex events sent by a create trigger."""
    for context_object in context_objects:
        if context_object.get(EVENT_TYPE, "") == CREATED_VERTEX:
            # Memgraph's created_vertex event always carries its vertex; a malformed event is refused, never skipped.
            if VERTEX not in context_object:
                raise ValueError("A created_vertex trigger event carries no vertex.")
            yield serialize_vertex(context_object.get(VERTEX, False))


def triggered_edge_documents(context_objects: list[mgp_Any]):
    """Yields edge documents for the created-edge events sent by a create trigger."""
    for context_object in context_objects:
        if context_object.get(EVENT_TYPE, "") == CREATED_EDGE:
            # Memgraph's created_edge event always carries its edge; a malformed event is refused, never skipped.
            if EDGE not in context_object:
                raise ValueError("A created_edge trigger event carries no edge.")
            yield serialize_edge(context_object.get(EDGE, False))


def database_vertex_documents(context: mgp_ProcCtx):
    """Yields one document per database vertex as the bulk helper consumes them, so memory follows the chunk settings."""
    for vertex in context.graph.vertices:
        yield serialize_vertex(vertex)


def database_edge_documents(context: mgp_ProcCtx):
    """Yields one document per database relationship (each counted once, from its source vertex)."""
    for vertex in context.graph.vertices:
        for edge in vertex.out_edges:
            yield serialize_edge(edge)


def counted_documents(documents, receipt: dict):
    """Passes documents through to a bulk helper while counting how many it consumed."""
    for document in documents:
        receipt[ATTEMPTED] = receipt.get(ATTEMPTED, 0) + 1
        yield document


def record_bulk_results(results, receipt: dict) -> None:
    """Records every rejected bulk item with its server-reported identity, status and reason."""
    rejected = receipt.get(REJECTED, [])
    for ok, item in results:
        if ok:
            continue
        if isinstance(item, dict) and item:
            for details in item.values():
                if isinstance(details, dict):
                    rejected.append(
                        {
                            ID: details.get(ID, ""),
                            STATUS: details.get(STATUS, 0),
                            ERROR: details.get(ERROR, ""),
                        }
                    )
                else:
                    rejected.append({ID: "", STATUS: 0, ERROR: str(details)})
        else:
            rejected.append({ID: "", STATUS: 0, ERROR: str(item)})


def elastic_search_streaming_bulk(
    objects,
    index_name: str,
    chunk_size: int = 500,
    max_chunk_bytes: int = 104857600,
    raise_on_error: bool = True,
    raise_on_exception: bool = True,
    max_retries: int = 0,
    initial_backoff: float = 2.0,
    max_backoff: float = 600.0,
    yield_ok: bool = True,
    client: mgp_Nullable[mgp_Any] = None,
) -> dict:
    (
        "\n    Sends streaming_bulk requests for the given objects to the provided index with the para"  # Continue literal.
        "meters specified.\n    Args:\n        objects (List[Any]): serialized nodes and edges that wil"  # Continue literal.
        "l be sent to the ElasticSearch.\n        index_name (str): The name of the index where you want to"  # Continue literal.
        " save the data.\n        chunk_size (int): The number of docs in one chunk sent to es (defaul"  # Continue literal.
        "t: 500).\n        max_chunk_bytes (int): The maximum size of the request in bytes (default: 1"  # Continue literal.
        "00MB).\n        raise_on_error (bool): Raise bulkIndexError containing errors (as .errors) fr"  # Continue literal.
        "om the execution of the last chunk when some occur. By default we raise.\n        raise_on_ex"  # Continue literal.
        "ception (bool): If False then don’t propagate exceptions from call to bulk and just report t"  # Continue literal.
        "he items that failed as failed.\n        max_retries (int): Maximum number of times a documen"  # Continue literal.
        "t will be retried when 429 is received, set to 0 (default) for no retries on 429.\n        in"  # Continue literal.
        "itial_backoff (float): The number of seconds we should wait before the first retry. Any subs"  # Continue literal.
        "equent retries will be powers of initial_backoff * 2**retry_number.\n        max_backoff (flo"  # Continue literal.
        "at): The maximum number of seconds a retry will wait.\n        yield_ok (float): If set to Fa"  # Continue literal.
        "lse will skip successful documents in the output.\n    Returns:\n        Dict[str, Any]: Receipt"  # Continue literal.
        " with attempted and indexed counts and every rejected item.\n"
    )
    receipt: dict = {ATTEMPTED: 0, REJECTED: []}
    if client is not None:
        results = streaming_bulk(
            client=client,
            index=index_name,
            actions=counted_documents(objects, receipt),
            chunk_size=chunk_size,
            max_chunk_bytes=max_chunk_bytes,
            initial_backoff=initial_backoff,
            max_backoff=max_backoff,
            yield_ok=yield_ok,
            raise_on_error=raise_on_error,
            raise_on_exception=raise_on_exception,
            max_retries=max_retries,
        )
        record_bulk_results(results, receipt)
    else:
        with leased_client(None) as active_client:
            results = streaming_bulk(
                client=active_client,
                index=index_name,
                actions=counted_documents(objects, receipt),
                chunk_size=chunk_size,
                max_chunk_bytes=max_chunk_bytes,
                initial_backoff=initial_backoff,
                max_backoff=max_backoff,
                yield_ok=yield_ok,
                raise_on_error=raise_on_error,
                raise_on_exception=raise_on_exception,
                max_retries=max_retries,
            )
            record_bulk_results(results, receipt)
    receipt[INDEXED] = receipt.get(ATTEMPTED, 0) - len(receipt.get(REJECTED, []))
    return receipt


def elastic_search_parallel_bulk(
    objects,
    index_name: str,
    thread_count: int = 8,
    chunk_size: int = 500,
    max_chunk_bytes: int = 104857600,
    raise_on_error: bool = True,
    raise_on_exception: bool = True,
    queue_size: int = 4,
    client: mgp_Nullable[mgp_Any] = None,
) -> dict:
    (
        "\n    Sends parallel_bulk requests for the given objects to the provided index with the param"  # Continue literal.
        "eters specified.\n    Args:\n        objects (List[Any]): Serialized nodes and edges that will"  # Continue literal.
        " be sent to the ElasticSearch.\n        index_name (str): The name of the index where you want to "  # Continue literal.
        "save the data.\n        thread_count (int): Size of the threadpool to use for the bulk reques"  # Continue literal.
        "ts.\n        chunk_size (int): The number of docs in one chunk sent to es (default: 500).\n   "  # Continue literal.
        "     max_chunk_bytes (int): The maximum size of the request in bytes (default: 100MB).\n     "  # Continue literal.
        "   raise_on_error (bool): Raise bulkIndexError containing errors (as .errors) from the execu"  # Continue literal.
        "tion of the last chunk when some occur. By default we raise.\n        raise_on_exception (boo"  # Continue literal.
        "l): If False then don’t propagate exceptions from call to bulk and just report the items tha"  # Continue literal.
        "t failed as failed.\n        queue_size (int): Size of the task queue between the main thread"  # Continue literal.
        " (producing chunks to send) and the processing threads.\n    Returns:\n        Dict[str, Any]: Rec"  # Continue literal.
        "eipt with attempted and indexed counts and every rejected item.\n"
    )
    receipt: dict = {ATTEMPTED: 0, REJECTED: []}
    window_size = (thread_count + max(queue_size, thread_count)) * chunk_size
    if client is not None:
        for window in batched(counted_documents(objects, receipt), window_size):
            results = parallel_bulk(
                client=client,
                index=index_name,
                actions=window,
                thread_count=thread_count,
                chunk_size=chunk_size,
                max_chunk_bytes=max_chunk_bytes,
                raise_on_error=raise_on_error,
                raise_on_exception=raise_on_exception,
                queue_size=queue_size,
            )
            record_bulk_results(results, receipt)
    else:
        with leased_client(None) as active_client:
            for window in batched(counted_documents(objects, receipt), window_size):
                results = parallel_bulk(
                    client=active_client,
                    index=index_name,
                    actions=window,
                    thread_count=thread_count,
                    chunk_size=chunk_size,
                    max_chunk_bytes=max_chunk_bytes,
                    raise_on_error=raise_on_error,
                    raise_on_exception=raise_on_exception,
                    queue_size=queue_size,
                )
                record_bulk_results(results, receipt)
    receipt[INDEXED] = receipt.get(ATTEMPTED, 0) - len(receipt.get(REJECTED, []))
    return receipt


def connect(
    elastic_url: str,
    ca_certs: str = "",
    elastic_user: str = "",
    elastic_password: str = "",
) -> mgp_Record:
    (
        "Establishes connection with the Elasticsearch. This configuration needs to be specific to th"  # Continue literal.
        "e Elasticsearch deployment. Uses basic authentication\n    Args:\n        elastic_url (str): U"  # Continue literal.
        "RL for connecting to the Elasticsearch instance.\n        ca_certs (str): Path to the certifi"  # Continue literal.
        "cate file.\n        elastic_user (str): The user trying to connect to the Elasticsearch.\n    "  # Continue literal.
        "    elastic_password (str): User's password for connecting to the Elasticsearch.\n    Returns"  # Continue literal.
        ":\n        mgp.Record(connection_status=mgp.Map): Connection info.\n"
    )
    candidate = build_es_client(elastic_url, ca_certs, elastic_user, elastic_password)
    published = False
    displaced_thread_slot = None
    displaced_default_slot = None
    try:
        info_resp = candidate.info()
        connection_status = dict(info_resp.body if hasattr(info_resp, "body") else info_resp)
        new_slot = {"client": candidate, "refs": 2}
        with connection_lock:
            displaced_thread_slot = getattr(thread_client_state, "slot", None)
            thread_client_state.slot = new_slot
            displaced_default_slot = connection.get(CLIENT)
            connection[CLIENT] = new_slot
        published = True
    finally:
        if not published:
            candidate.close()
    release_slot(displaced_thread_slot)
    release_slot(displaced_default_slot)
    logger.info(f"Client info: {connection_status}")
    computed_return_value = mgp_Record(connection_status=connection_status)
    return computed_return_value


connect.__annotations__["return"] = mgp_Record(connection_status=mgp_Map)
connect = mgp_read_proc(connect)


def schema_section(schema: dict, path: tuple) -> dict:
    """Returns the nested mapping at path inside a loaded index schema, failing when the schema does not contain it."""
    section = schema
    for step in path:
        if isinstance(step, int):
            if not isinstance(section, list) or not 0 <= step < len(section):
                raise ValueError(f"Index schema has no section {path}.")
            section = section[step]
        else:
            if not isinstance(section, dict) or step not in section:
                raise ValueError(f"Index schema has no section {path}.")
            section = section.get(step, {})
    if not isinstance(section, dict):
        raise ValueError(f"Index schema section {path} is not a mapping.")
    return section


def create_index(
    index_name: str,
    schema_path: str,
    schema_parameters: mgp_Map,
    connection_config: mgp_Nullable[mgp_Map] = None,
) -> mgp_Record:
    """Creates index with the given index name.
    Args:
        index_name (str): Name of the index that needs to be created.
        schema_path (str): Path to the schema from where it will be loaded.
        schema_parameters: Dict[str, Any]
            number_of_shards (int): Number of shards index will use.
            number_of_replicas (int): Number of replicas index will use.
            analyzer (str): Custom analyzer, can be set to any legal Elasticsearch analyzer.
    Returns:
       mgp.Map: Response message from Elasticsearch service.
    """
    with open(schema_path, "r", encoding="utf-8") as schema_file:
        schema_json = json_loads(schema_file.read())
    if NUMBER_OF_SHARDS in schema_parameters:
        number_of_shards = schema_parameters.get(NUMBER_OF_SHARDS, 0)
        schema_section(schema_json, (SETTINGS, INDEX))[NUMBER_OF_SHARDS] = number_of_shards
        logger.info(f"Number of shards updated to: {number_of_shards}")
    if NUMBER_OF_REPLICAS in schema_parameters:
        number_of_replicas = schema_parameters.get(NUMBER_OF_REPLICAS, 0)
        schema_section(schema_json, (SETTINGS, INDEX))[NUMBER_OF_REPLICAS] = number_of_replicas
        logger.info(f"Number of replicas updated to: {number_of_replicas}")
    if ANALYZER in schema_parameters and INDEX_TYPE in schema_parameters:
        analyzer = schema_parameters.get(ANALYZER, "")
        schema_section(schema_json, (MAPPINGS, DYNAMIC_TEMPLATES, 1, STRING, MAPPING))[ANALYZER] = analyzer
        raw_template = MEM_CATEGORIES_HAS_RAW if schema_parameters.get(INDEX_TYPE, "") == VERTEX else MEM_TYPE_HAS_RAW
        schema_section(schema_json, (MAPPINGS, DYNAMIC_TEMPLATES, 0, raw_template, MAPPING))[ANALYZER] = analyzer
        logger.info(f"Analyzer set to: {analyzer}")
    logger.info(f"Schema dict: {schema_json}")
    with leased_client(connection_config) as active_client:
        create_resp = active_client.options(ignore_status=400).indices.create(index=index_name, body=schema_json)
        body = create_resp.body if hasattr(create_resp, "body") else create_resp
    computed_return_value = mgp_Record(response=dict(body))
    return computed_return_value


create_index.__annotations__["return"] = mgp_Record(response=mgp_Map)
create_index = mgp_read_proc(create_index)


def index_db(
    context: mgp_ProcCtx,
    node_index: str,
    edge_index: str,
    thread_count: int = 1,
    chunk_size: int = 500,
    max_chunk_bytes: int = 104857600,
    raise_on_error: bool = True,
    raise_on_exception: bool = True,
    max_retries: int = 0,
    initial_backoff: float = 2.0,
    max_backoff: float = 600.0,
    yield_ok: bool = True,
    queue_size: int = 4,
    connection_config: mgp_Nullable[mgp_Map] = None,
) -> mgp_Record:
    # Now create iterable of documents that need to be indexed
    (
        "The method serializes all vertices and relationships that are in Memgraph DB to an ElasticSe"  # Continue literal.
        "arch schema.\n    Args:\n        context (mgp.ProcCtx): Reference to the executing context.\n  "  # Continue literal.
        "      node_index (str): The name of the node index. Can be used for both streaming and paral"  # Continue literal.
        "lel bulk.\n        edge_index (str): The name of the edge index. Can be used for both streami"  # Continue literal.
        "ng and parallel bulk.\n        chunk_size (int): The number of docs in one chunk sent to es ("  # Continue literal.
        "default: 500).\n        max_chunk_bytes (int): The maximum size of the request in bytes (defa"  # Continue literal.
        "ult: 100MB).\n        raise_on_error (bool): Raise bulkIndexError containing errors (as .erro"  # Continue literal.
        "rs) from the execution of the last chunk when some occur. By default we raise.\n        raise"  # Continue literal.
        "_on_exception (bool): If False then don’t propagate exceptions from call to bulk and just re"  # Continue literal.
        "port the items that failed as failed.\n        max_retries (int): Maximum number of times a d"  # Continue literal.
        "ocument will be retried when 429 is received, set to 0 (default) for no retries on 429.\n    "  # Continue literal.
        "    initial_backoff (float): The number of seconds we should wait before the first retry. An"  # Continue literal.
        "y subsequent retries will be powers of initial_backoff * 2**retry_number.\n        max_backof"  # Continue literal.
        "f (float): The maximum number of seconds a retry will wait.\n        yield_ok (float): If set"  # Continue literal.
        " to False will skip successful documents in the output.\n        thread_count (int): Size of "  # Continue literal.
        "the threadpool to use for the bulk requests.\n        queue_size (int): Size of the task queu"  # Continue literal.
        "e between the main thread (producing chunks to send) and the processing threads.\n    Returns"  # Continue literal.
        ":\n        mgp.Record(nodes=int, edges=int, rejected_nodes=mgp.List[mgp.Map], rejected_edges=m"  # Continue literal.
        "gp.List[mgp.Map]): Numbers of nodes and edges indexed, and every rejected item with its id, s"  # Continue literal.
        "tatus and error.\n"
    )
    if thread_count < 1:
        raise ValueError("Number of threads must be positive number. ")
    if chunk_size < 1:
        raise ValueError("Chunk size must be positive number. ")
    with leased_client(connection_config) as active_client:
        if thread_count == 1:
            node_receipt = elastic_search_streaming_bulk(
                database_vertex_documents(context),
                node_index,
                chunk_size,
                max_chunk_bytes,
                raise_on_error,
                raise_on_exception,
                max_retries,
                initial_backoff,
                max_backoff,
                yield_ok,
                client=active_client,
            )
            edge_receipt = elastic_search_streaming_bulk(
                database_edge_documents(context),
                edge_index,
                chunk_size,
                max_chunk_bytes,
                raise_on_error,
                raise_on_exception,
                max_retries,
                initial_backoff,
                max_backoff,
                yield_ok,
                client=active_client,
            )
        else:
            node_receipt = elastic_search_parallel_bulk(
                database_vertex_documents(context),
                node_index,
                thread_count,
                chunk_size,
                max_chunk_bytes,
                raise_on_error,
                raise_on_exception,
                queue_size,
                client=active_client,
            )
            edge_receipt = elastic_search_parallel_bulk(
                database_edge_documents(context),
                edge_index,
                thread_count,
                chunk_size,
                max_chunk_bytes,
                raise_on_error,
                raise_on_exception,
                queue_size,
                client=active_client,
            )

    computed_return_value = mgp_Record(
        nodes=node_receipt.get(INDEXED, 0),
        edges=edge_receipt.get(INDEXED, 0),
        rejected_nodes=node_receipt.get(REJECTED, []),
        rejected_edges=edge_receipt.get(REJECTED, []),
    )
    return computed_return_value


index_db.__annotations__["return"] = mgp_Record(
    nodes=int,
    edges=int,
    rejected_nodes=mgp_List[mgp_Map],
    rejected_edges=mgp_List[mgp_Map],
)
index_db = mgp_read_proc(index_db)


def index(
    createdObjects: mgp_List[mgp_Map],
    node_index: str,
    edge_index: str,
    thread_count: int = 1,
    chunk_size: int = 500,
    max_chunk_bytes: int = 104857600,
    raise_on_error: bool = True,
    raise_on_exception: bool = True,
    max_retries: int = 0,
    initial_backoff: float = 2.0,
    max_backoff: float = 600.0,
    yield_ok: bool = True,
    queue_size: int = 4,
    connection_config: mgp_Nullable[mgp_Map] = None,
) -> mgp_Record:
    # Now create iterable of documents that need to be indexed
    (
        "The method serializes all vertices and relationships that came into the Memgraph DB to an El"  # Continue literal.
        "asticSearch schema and sends streaming_bulk request to ElasticSearch's API.\n    Args:\n      "  # Continue literal.
        "  createdObjects (List[Di"  # Continue literal.
        "ct[str, Any]]): List of all objects that were created and then sent as arguments to this met"  # Continue literal.
        'hod with the help of "create trigger".\n        node_index (str): The name of the node index.'  # Continue literal.
        "\n        edge_index (str): The name of the edge index.\n        chunk_size (int): The number "  # Continue literal.
        "of docs in one chunk sent to es (default: 500).\n        max_chunk_bytes (int): The maximum s"  # Continue literal.
        "ize of the request in bytes (default: 100MB).\n        raise_on_error (bool): Raise bulkIndex"  # Continue literal.
        "Error containing errors (as .errors) from the execution of the last chunk when some occur. B"  # Continue literal.
        "y default we raise.\n        raise_on_exception (bool): If False then don’t propagate excepti"  # Continue literal.
        "ons from call to bulk and just report the items that failed as failed.\n        max_retries ("  # Continue literal.
        "int): Maximum number of times a document will be retried when 429 is received, set to 0 (def"  # Continue literal.
        "ault) for no retries on 429.\n        initial_backoff (float): The number of seconds we shoul"  # Continue literal.
        "d wait before the first retry. Any subsequent retries will be powers of initial_backoff * 2*"  # Continue literal.
        "*retry_number.\n        max_backoff (float): The maximum number of seconds a retry will wait."  # Continue literal.
        "\n        yield_ok (float): If set to False will skip successful documents in the output.\n   "  # Continue literal.
        "     thread_count (int): Size of the threadpool to use for the bulk requests.\n        queue_"  # Continue literal.
        "size (int): Size of the task queue between the main thread (producing chunks to send) and th"  # Continue literal.
        "e processing threads.\n    Returns:\n        mgp.Record(nodes=int, edges=int, rejected_"  # Continue literal.
        "nodes=mgp.List[mgp.Map], rejected_edges=mgp.List[mgp.Map]): Numbers of nodes and edges indexed, "  # Continue literal.
        "and every rejected item with its id, status and error.\n"
    )
    if thread_count < 1:
        raise ValueError("Number of threads must be positive number. ")
    if chunk_size < 1:
        raise ValueError("Chunk size must be positive number. ")
    with leased_client(connection_config) as active_client:
        if thread_count == 1:
            node_receipt = elastic_search_streaming_bulk(
                triggered_vertex_documents(createdObjects),
                node_index,
                chunk_size,
                max_chunk_bytes,
                raise_on_error,
                raise_on_exception,
                max_retries,
                initial_backoff,
                max_backoff,
                yield_ok,
                client=active_client,
            )
            edge_receipt = elastic_search_streaming_bulk(
                triggered_edge_documents(createdObjects),
                edge_index,
                chunk_size,
                max_chunk_bytes,
                raise_on_error,
                raise_on_exception,
                max_retries,
                initial_backoff,
                max_backoff,
                yield_ok,
                client=active_client,
            )
        else:
            node_receipt = elastic_search_parallel_bulk(
                triggered_vertex_documents(createdObjects),
                node_index,
                thread_count,
                chunk_size,
                max_chunk_bytes,
                raise_on_error,
                raise_on_exception,
                queue_size,
                client=active_client,
            )
            edge_receipt = elastic_search_parallel_bulk(
                triggered_edge_documents(createdObjects),
                edge_index,
                thread_count,
                chunk_size,
                max_chunk_bytes,
                raise_on_error,
                raise_on_exception,
                queue_size,
                client=active_client,
            )

    computed_return_value = mgp_Record(
        nodes=node_receipt.get(INDEXED, 0),
        edges=edge_receipt.get(INDEXED, 0),
        rejected_nodes=node_receipt.get(REJECTED, []),
        rejected_edges=edge_receipt.get(REJECTED, []),
    )
    return computed_return_value


index.__annotations__["return"] = mgp_Record(
    nodes=int,
    edges=int,
    rejected_nodes=mgp_List[mgp_Map],
    rejected_edges=mgp_List[mgp_Map],
)
index = mgp_read_proc(index)


def reindex(
    source_index: mgp_Any,
    target_index: str,
    query: str,
    chunk_size: int = 500,
    scroll: str = "5m",
    op_type: mgp_Nullable[str] = None,
    connection_config: mgp_Nullable[mgp_Map] = None,
) -> mgp_Record:
    (
        "Reindex all documents that satisfy a given query from one index to another, potentially (if "  # Continue literal.
        "target_client is specified) on a different cluster. If you don’t specify the query you will "  # Continue literal.
        "reindex all the documents.\n    Args:\n        "  # Continue literal.
        "updatatedObjects (List[Dict[str, Any]]): List of all objects that were u"  # Continue literal.
        'pdated and then sent as arguments to this method with the help of the "update trigger".\n    '  # Continue literal.
        "    source_index (Union[str, List[str]]): Identifies source index(or more of them) from wher"  # Continue literal.
        "e documents need to be indexed.\n        target_index (str): Identifies target index to where"  # Continue literal.
        " documents need to be indexed.\n        query (str): Query written as JSON.\n        chunk_siz"  # Continue literal.
        "e (int): Number of docs in one chunk sent to es (default: 500).\n        scroll (str): Specif"  # Continue literal.
        "ies how long a consistent view of the index should be maintained for scrolled search.\n      "  # Continue literal.
        "  op_type (Optional[str]): Explicit operation type. Defaults to ‘_index’. Data streams must "  # Continue literal.
        "be set to ‘create’. If not specified, will auto-detect if target_index is a data stream.\n   "  # Continue literal.
        " Returns:\n        response (str): Number of documents matched by a query in the source_index"  # Continue literal.
        ".\n"
    )
    if op_type is not None and op_type not in REINDEX_OP_TYPES:
        raise ValueError(f"Unsupported reindex op_type {op_type!r}; expected one of {REINDEX_OP_TYPES}.")
    with leased_client(connection_config) as active_client:
        response = elasticsearch_helpers.reindex(
            client=active_client,
            source_index=source_index,
            target_index=target_index,
            query=json_loads(query),
            chunk_size=chunk_size,
            scroll=scroll,
            op_type=op_type,
        )
    computed_return_value = mgp_Record(response=str(response[0]))
    return computed_return_value


reindex.__annotations__["return"] = mgp_Record(response=str)
reindex = mgp_read_proc(reindex)


def scan(
    index_name: str,
    query: str,
    scroll: str = "5m",
    raise_on_error: bool = True,
    preserve_order: bool = False,
    size: int = 1000,
    from_: int = 0,
    request_timeout: mgp_Nullable[float] = None,
    clear_scroll: bool = True,
    max_items: mgp_Nullable[int] = None,
    connection_config: mgp_Nullable[mgp_Map] = None,
) -> mgp_Record:
    (
        "Runs a query on a index specified by the index_name.\n    Args:\n        "  # Continue literal.
        "index_name (str): A name of the index.\n       "  # Continue literal.
        " query (str): Query written as JSON.\n        scroll (int): Specifies how long a consistent v"  # Continue literal.
        "iew of the index should be maintained for scrolled search.\n        raise_on_error (bool): Ra"  # Continue literal.
        "ises an exception (ScanError) if an error is encountered (some shards fail to execute). By d"  # Continue literal.
        "efault we raise.\n        preserve_order (bool): Don’t set the search_type to scan - this wil"  # Continue literal.
        "l cause the scroll to paginate with preserving the order. Note that this can be an extremely"  # Continue literal.
        " expensive operation and can easily lead to unpredictable results, use with caution.\n       "  # Continue literal.
        " size (int): Size (per shard) of the batch send at each iteration.\n        from (int): Start"  # Continue literal.
        "ing document offset. By default, you cannot page through more than 10,000 hits using the fro"  # Continue literal.
        "m and size parameters. To page through more hits, use the search_after parameter.\n        re"  # Continue literal.
        "quest_timeout (mgp.Nullable[float]): Explicit timeout for each call to scan.\n        clear_s"  # Continue literal.
        "croll (bool): Explicitly calls delete on the scroll id via the clear scroll API at the end o"  # Continue literal.
        "f the method on completion or error, defaults to true.\n        max_items (mgp.Nullable[int]): "  # Continue literal.
        "Most hits to return; null returns every hit. Reaching it stops the scroll and clears it whe"  # Continue literal.
        "n clear_scroll is true.\n    Returns:\n         mgp.Record(items=mgp.List[mgp.Map], complete=b"  # Continue literal.
        "ool): Hits matched by the query, and whether they are all of them (false when max_items stop"  # Continue literal.
        "ped the scan before the last hit).\n"
    )
    if max_items is not None and max_items < 0:
        raise ValueError("max_items must not be negative.")
    with leased_client(connection_config) as active_client:
        hits = elasticsearch_helpers.scan(
            active_client,
            query=json_loads(query),
            index=index_name,
            scroll=scroll,
            raise_on_error=raise_on_error,
            preserve_order=preserve_order,
            size=size,
            request_timeout=request_timeout,
            clear_scroll=clear_scroll,
            from_=from_,
        )
        if not isinstance(hits, Generator):
            raise TypeError("Elasticsearch scan must return a generator with owned scroll cleanup")
        items = []
        complete = True
        try:
            for hit in hits:
                if max_items is not None and len(items) == max_items:
                    complete = False
                    break
                items.append(hit)
        finally:
            hits.close()

    computed_return_value = mgp_Record(items=items, complete=complete)
    return computed_return_value


scan.__annotations__["return"] = mgp_Record(items=mgp_List[mgp_Map], complete=bool)
scan = mgp_read_proc(scan)


def search(
    index_name: str,
    query: str,
    size: int = 1000,
    from_: int = 0,
    aggregations: mgp_Nullable[mgp_Map] = None,
    aggs: mgp_Nullable[mgp_Map] = None,
    connection_config: mgp_Nullable[mgp_Map] = None,
) -> mgp_Record:
    """Searches for all documents by specifying query and index.
    Args:
        index_name (str): A name of the index.
        query (str): Query written as JSON.
        aggregations (Optional[Mapping[str, Mapping[str, Any]]]): -
        aggs (Optional[Mapping[str, Mapping[str, Any]]]): -
    Returns:
         mgp.Record(items=mgp.List[mgp.Map]): List of all items matched by the specific query.
    """
    if aggregations is not None and aggs is not None:
        raise ValueError("Pass aggregations or aggs, not both; they are the same request field.")
    with leased_client(connection_config) as active_client:
        response = active_client.search(
            index=index_name,
            query=json_loads(query),
            aggregations=aggregations,
            aggs=aggs,
            size=size,
            from_=from_,
        )
    body = response.body if hasattr(response, "body") else response
    found = body.get(HITS, {})
    result = {
        HITS: {HITS: found.get(HITS, []), TOTAL: found.get(TOTAL, {})},
        AGGREGATIONS: body.get(AGGREGATIONS, {}),
    }

    computed_return_value = mgp_Record(result=result)
    return computed_return_value


search.__annotations__["return"] = mgp_Record(result=mgp_Map)
search = mgp_read_proc(search)
