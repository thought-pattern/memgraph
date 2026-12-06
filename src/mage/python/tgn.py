(
    "\nThis module represents entry point to temporal graph networks Python implementation of Temp"  # Continue literal.
    "oral graph networks for\ndeep learning on dynamic graphs paper https://arxiv.org/pdf/2006.106"  # Continue literal.
    "37.pdf introduced by E.Rossi [erossi@twitter.com]\nduring his work in Twitter.\n\nTemporal grap"  # Continue literal.
    "h networks(TGNs) is a graph neural network method on dynamic graphs. In the recent years,\ngr"  # Continue literal.
    "aph neural networks have become very popular due to their ability to perform a wide variatio"  # Continue literal.
    "n of machine learning\ntasks on graphs, such as link prediction, node classification and so o"  # Continue literal.
    "n. This rise started with Graph convolutional\nnetworks introduced by Kipf et al, following b"  # Continue literal.
    "y GraphSAGE introduced by Hamilton et al, and in recent years new\nmethod was presented which"  # Continue literal.
    " introduces attention mechanism to graphs, known as Graph attention networks, by Veličković\n"  # Continue literal.
    "et al. Last two methods offer great possibility for inductive learning. But they haven't bee"  # Continue literal.
    "n specifically developed\nto handle different events occurring on graphs, such as node featur"  # Continue literal.
    "es update, node deletion, edge deletion and so on.\n\nIn his work, Rossi et al introduced to u"  # Continue literal.
    "s Temporal graph networks which present great possibility to do graph machine\nlearning on st"  # Continue literal.
    "ream of data, use-case occurring more often in recent years.\n\nWhat we have covered in this m"  # Continue literal.
    "odule\n  * **link prediction** - train your **TGN** to predict new **links/edges** and **node"  # Continue literal.
    " classification** - predict labels of nodes from graph structure and **node/edge** features\n"  # Continue literal.
    "  * **graph attention layer** embedding calculation and **graph sum layer** embedding layer "  # Continue literal.
    "calculation\n  * **mean** and **last** as message aggregators\n  * **mlp** and **identity(conc"  # Continue literal.
    "atenation)** as message functions\n  * **gru** and **rnn** as memory updater\n  * **uniform** "  # Continue literal.
    "temporal neighborhood sampler\n  * **memory** store and **raw message store**\n\nas introduced "  # Continue literal.
    "by **[Rossi et al](https://emanuelerossi.co.uk/)**.\n\nFollowing means **you** can use **TGN**"  # Continue literal.
    " to be able to **predict edges** or  to perform **node classification** tasks, with **graph "  # Continue literal.
    "attention layer** or **graph sum layer**, by using\neither **mean** or **last** as message ag"  # Continue literal.
    "gregator, **mlp** or **identity** as message function, and finally  **gru** or **rnn** as me"  # Continue literal.
    "mory updater.\n\n\n************************************************** IMPORTANT ***************"  # Continue literal.
    "***************************\n\nTo start exploring our module, jump to python/mage/tgn/definiti"  # Continue literal.
    "ons/instances.py and pick one of the implementations,\neither TGNEdgesSelfSupervised for self"  # Continue literal.
    " supervised learning on edges or TGNSupervised for supervised learning on nodes classificati"  # Continue literal.
    "on.\n\nEach of those methods consist of following steps you should look for in the module:\n * "  # Continue literal.
    "self._process_previous_batches - if you follow paper this will include calculating of messag"  # Continue literal.
    "es collected for each node\n    (python/mage/tgn/definitions/message_function.py), aggregatio"  # Continue literal.
    "n of messages (python/mage/tgn/definitions/message_aggregator.py)\n    and finally memory upd"  # Continue literal.
    "ate part in (python/mage/tgn/definitions/memory_updater.py)\n * self._get_graph_data -> after"  # Continue literal.
    "wards we create computation graph used by graph attention layer or graph sum layer\n *  self."  # Continue literal.
    "_process_current_batch -> final step includes processing of current batch, updating raw mess"  # Continue literal.
    "age store from\n interaction events, and preparing our **raw_message_store** for next batches"  # Continue literal.
    "\n\n\nWhat is **not** implemented in the module:\n  * **node update/deletion events** since they"  # Continue literal.
    " occur very rarely - although we have prepared a terrain\n  * **edge deletion** events\n  * **"  # Continue literal.
    "time projection** embedding calculation and **identity** embedding calculation since author "  # Continue literal.
    "mentions\n    they perform very poorly on all datasets - although it is trivial to add new la"  # Continue literal.
    "yer\n\n\nWhat we believe we did and author probably failed to do:\n * Embedding calculation seem"  # Continue literal.
    "s to be off in authors work on GitHub page: https://github.com/twitter-research/tgn.\n    One"  # Continue literal.
    " of our developers of module dropped an issue on GitHub page of twitter-research, but they s"  # Continue literal.
    "eem to be too busy,\n    can't blame them.\n    Problem seems that author doesn't use newly ca"  # Continue literal.
    "lculated embeddings in next layers, but instead uses raw features from 0th layer,\n    which "  # Continue literal.
    "according to paper is wrong.\n\n\n"
)

from enum import Enum as enum_Enum
from math import ceil
from time import time as time_time

from mgp import (
    Edge as mgp_Edge,
    List as mgp_List,
    Map as mgp_Map,
    Number as mgp_Number,
    ProcCtx as mgp_ProcCtx,
    Record as mgp_Record,
    Vertex as mgp_Vertex,
    read_proc as mgp_read_proc,
)
from numpy import (
    array as np_array,
    concatenate as np_concatenate,
    empty as np_empty,
    ndarray as np_ndarray,
    ones as np_ones,
    random as np_random,
    rint as np_rint,
    sum as np_sum,
    zeros as np_zeros,
)
from torch import (
    Tensor as torch_Tensor,
    cat as torch_cat,
    cuda as torch_cuda,
    device as torch_device,
    float as torch_float,
    nn as torch_nn,
    no_grad as torch_no_grad,
    ones as torch_ones,
    optim as torch_optim,
    tensor as torch_tensor,
    zeros as torch_zeros,
)

from mage.tgn.constants import (
    MemoryUpdaterType,
    MessageAggregatorType,
    MessageFunctionType,
    TGNLayerType,
)
from mage.tgn.definitions.instances import (
    TGNGraphAttentionEdgeSelfSupervised,
    TGNGraphAttentionSupervised,
    TGNGraphSumEdgeSelfSupervised,
    TGNGraphSumSupervised,
)
from mage.tgn.definitions.tgn import TGN
from mage.tgn.helper.simple_mlp import MLP

###################
# params and classes
##################


# params TGN must receive
class TGNParameters:
    """Names of the TGN parameters set_params accepts."""

    NUM_OF_LAYERS = "num_of_layers"
    LAYER_TYPE = "layer_type"
    MEMORY_DIMENSION = "memory_dimension"
    TIME_DIMENSION = "time_dimension"
    NUM_EDGE_FEATURES = "num_edge_features"
    NUM_NODE_FEATURES = "num_node_features"
    MESSAGE_DIMENSION = "message_dimension"
    NUM_NEIGHBORS = "num_neighbors"
    EDGE_FUNCTION_TYPE = "edge_message_function_type"
    MESSAGE_AGGREGATOR_TYPE = "message_aggregator_type"
    MEMORY_UPDATER_TYPE = "memory_updater_type"
    NUM_ATTENTION_HEADS = "num_attention_heads"
    DEVICE = "device"


class OptimizerParameters:
    LEARNING_RATE = "learning_rate"
    WEIGHT_DECAY = "weight_decay"


class MemgraphObjectsProperties:
    NODE_FEATURES_PROPERTY = "node_features_property"
    EDGE_FEATURES_PROPERTY = "edge_features_property"
    NODE_LABELS_PROPERTY = "node_label_property"


class OtherProperties:
    LEARNING_TYPE = "learning_type"
    DEVICE_TYPE = "device_type"
    BATCH_SIZE = "batch_size"


class LearningType(enum_Enum):
    Supervised = "supervised"
    SelfSupervised = "self_supervised"


class DeviceType(enum_Enum):
    CUDA = "cuda"
    CPU = "cpu"


class TGNMode(enum_Enum):
    Train = "train"
    Eval = "eval"


##############################
# global tgn training variables
##############################

# The TGN session exists only after set_params has admitted a configuration; tgn_initialized records that.
# The model, its prediction head, their optimizer and the training device are the session's torch objects.
tgn_model: TGN
tgn_head: MLP
tgn_optimizer: torch_optim.Adam
tgn_device: torch_device
# The session's plain state, as set_tgn establishes it:
#   config (dict): TGN constructor parameters, including the device
#   m_loss (list[float]): training-batch losses since the session or the current train_and_eval epoch began
#   tgn_mode (TGNMode): Train or Eval; a session starts in Train
#   learning_type (LearningType): SelfSupervised (link prediction) or Supervised (node labels)
#   all_edges (set[tuple[int, int]]): (source, destination) pairs seen, used for negative sampling
#   all_embeddings (dict[int, np.ndarray]): newest embedding per node
#   results_per_epochs (dict[int, list[mgp.Record]]): batch result records per epoch
#   current_epoch (int), global_edge_count (int), train_eval_index_split (int): stream counters; a zero split means
#       set_eval was not called
#   memgraph_objects_properties (dict): feature and label property names
#   admitted_params (dict): the parameters set_params admitted; reset re-establishes the session from them
query_module_tgn: dict = {}
# The pending batch, as reset_tgn_batch establishes it: current_batch_size (int), sources, destinations, timestamps
# and edge_idxs (int arrays), node_features and edge_features (dict of feature tensors per ID), batch_size (int) and
# labels (an (n, 2) array of source and destination labels).
query_module_tgn_batch: dict = {}
tgn_initialized = False

##############################
# constants
##############################

EPOCH_START = 1

# Both learning types score probabilities against 0/1 targets; the loss holds no parameters or state.
PREDICTION_LOSS = torch_nn.BCELoss()

DEFINED_INPUT_TYPES = {
    "learning_type": str,
    "batch_size": int,
    TGNParameters.NUM_OF_LAYERS: int,
    TGNParameters.LAYER_TYPE: str,
    TGNParameters.MEMORY_DIMENSION: int,
    TGNParameters.TIME_DIMENSION: int,
    TGNParameters.NUM_EDGE_FEATURES: int,
    TGNParameters.NUM_NODE_FEATURES: int,
    TGNParameters.MESSAGE_DIMENSION: int,
    TGNParameters.NUM_NEIGHBORS: int,
    TGNParameters.EDGE_FUNCTION_TYPE: str,
    TGNParameters.MESSAGE_AGGREGATOR_TYPE: str,
    TGNParameters.MEMORY_UPDATER_TYPE: str,
}

DEFAULT_VALUES = {
    OtherProperties.LEARNING_TYPE: "self_supervised",
    OtherProperties.BATCH_SIZE: 200,
    TGNParameters.NUM_OF_LAYERS: 2,
    TGNParameters.LAYER_TYPE: "graph_attn",
    TGNParameters.MEMORY_DIMENSION: 100,
    TGNParameters.TIME_DIMENSION: 100,
    TGNParameters.NUM_EDGE_FEATURES: 50,
    TGNParameters.NUM_NODE_FEATURES: 50,
    TGNParameters.MESSAGE_DIMENSION: 100,
    TGNParameters.NUM_NEIGHBORS: 15,
    TGNParameters.EDGE_FUNCTION_TYPE: "identity",
    TGNParameters.MESSAGE_AGGREGATOR_TYPE: "last",
    TGNParameters.MEMORY_UPDATER_TYPE: "gru",
    TGNParameters.NUM_ATTENTION_HEADS: 1,
    MemgraphObjectsProperties.NODE_FEATURES_PROPERTY: "features",
    MemgraphObjectsProperties.EDGE_FEATURES_PROPERTY: "features",
    MemgraphObjectsProperties.NODE_LABELS_PROPERTY: "label",
    OptimizerParameters.LEARNING_RATE: 1e-4,
    OptimizerParameters.WEIGHT_DECAY: 5e-5,
    OtherProperties.DEVICE_TYPE: "cuda",
}

# A session starts in Train mode, and its learning type defaults to the configured default.
INITIAL_TGN_MODE = TGNMode.Train
DEFAULT_LEARNING_TYPE = LearningType(DEFAULT_VALUES.get(OtherProperties.LEARNING_TYPE, ""))


#############################
# global helpers
#############################
def update_epoch_counter() -> int:
    current_epoch = query_module_tgn.get("current_epoch", 0) + 1
    query_module_tgn["current_epoch"] = current_epoch
    return current_epoch


def get_current_epoch() -> int:
    current_epoch = query_module_tgn.get("current_epoch", 0)
    return current_epoch


def get_current_batch() -> int:
    results_per_epochs = query_module_tgn.get("results_per_epochs", {})
    computed_return_value = len(results_per_epochs.get(get_current_epoch(), []))
    return computed_return_value


def initialize_results_per_epoch(current_epoch: int) -> bool:
    query_module_tgn.get("results_per_epochs", {})[current_epoch] = []
    return False


def set_global_edge_count(new_global_edge_count: int) -> int:
    query_module_tgn["global_edge_count"] = new_global_edge_count
    return new_global_edge_count


def append_batch_record_curr_epoch(current_epoch: int, record: mgp_Record) -> dict[int, list[mgp_Record]]:
    results_per_epochs = query_module_tgn.get("results_per_epochs", {})
    assert current_epoch in results_per_epochs, "Current epoch not defined"
    results_per_epochs.get(current_epoch, []).append(record)
    return results_per_epochs


def get_output_records() -> list[mgp_Record]:
    results_per_epochs = query_module_tgn.get("results_per_epochs", {})
    output_records = []

    # epochs without streamed batches have no entry, so recorded epochs need not be contiguous from EPOCH_START
    for epoch in sorted(results_per_epochs):
        output_records.extend(results_per_epochs.get(epoch, []))
    return output_records


def is_tgn_initialized() -> bool:
    return tgn_initialized


def get_link_score(src_tensor: torch_Tensor, dest_tensor: torch_Tensor) -> torch_Tensor:
    # along columns
    x = torch_cat([src_tensor, dest_tensor], dim=1)
    # head output (pairs, 1) -> one score per pair; only the final channel axis is removed, so one pair stays (1,)
    computed_return_value = tgn_head(x).squeeze(dim=-1)
    return computed_return_value


#####################################

# init function

#####################################


def set_tgn(
    learning_type: LearningType,
    device_type: DeviceType,
    tgn_config: dict,
    optimizer_config: dict,
    memgraph_objects_properties_config: dict,
    admitted_params: dict,
) -> bool:
    global query_module_tgn, tgn_model, tgn_head, tgn_optimizer, tgn_device, tgn_initialized

    if device_type == device_type.CUDA and torch_cuda.is_available():
        device = torch_device("cuda")
    else:
        device = torch_device("cpu")

    tgn_config[TGNParameters.DEVICE] = device

    # A node's embedding is its memory followed by its features. Graph sum layers are used only when configured;
    # every other layer type gets graph attention.
    is_graph_sum = tgn_config.get(TGNParameters.LAYER_TYPE, TGNLayerType.GraphAttentionEmbedding) == TGNLayerType.GraphSumEmbedding
    embedding_dimension = tgn_config.get(TGNParameters.MEMORY_DIMENSION, 0) + tgn_config.get(TGNParameters.NUM_NODE_FEATURES, 0)
    if learning_type == LearningType.SelfSupervised:
        # Self-supervised learning predicts edges: the head scores the concatenated source and destination
        # embeddings, as the original implementation does (rather than their Hadamard product).
        if is_graph_sum:
            tgn = TGNGraphSumEdgeSelfSupervised(**tgn_config).to(device)
        else:
            tgn = TGNGraphAttentionEdgeSelfSupervised(**tgn_config).to(device)
        head_in_features = embedding_dimension * 2
        mlp = MLP([head_in_features, head_in_features // 2, 1]).to(device=device)
    else:
        # Supervised learning predicts each node's label probability from its embedding.
        if is_graph_sum:
            tgn = TGNGraphSumSupervised(**tgn_config).to(device)
        else:
            tgn = TGNGraphAttentionSupervised(**tgn_config).to(device)
        mlp = MLP([embedding_dimension, 64, 1]).to(device=device)

    # both learning modes compute their loss through the prediction head, so the optimizer owns its parameters too
    optimizer = torch_optim.Adam(
        [*tgn.parameters(), *mlp.parameters()],
        lr=optimizer_config.get(OptimizerParameters.LEARNING_RATE, 0.0),
        weight_decay=optimizer_config.get(OptimizerParameters.WEIGHT_DECAY, 0.0),
    )

    tgn_model = tgn
    tgn_head = mlp
    tgn_optimizer = optimizer
    tgn_device = device
    query_module_tgn = {
        "config": tgn_config,
        "m_loss": [],
        "tgn_mode": INITIAL_TGN_MODE,
        "learning_type": learning_type,
        "all_edges": set(),
        "all_embeddings": {},
        "all_embedding_timestamps": {},
        "results_per_epochs": {},
        "current_epoch": EPOCH_START,
        "global_edge_count": 0,
        "train_eval_index_split": 0,  # this number represent number of edges when set_eval function was called
        "memgraph_objects_properties": memgraph_objects_properties_config,
        "admitted_params": admitted_params,
    }
    tgn_initialized = True
    return False


#
# Helper functions
#


def draw_unobserved_pairs(
    known_nodes: list[int], observed: set, count: int, allow_self_pairs: bool, replace: bool
) -> list[tuple[int, int]]:
    """
    Draws count random pairs of known_nodes that are not in observed, rejecting observed pairs, and self pairs unless
    allowed, as they come up. Pairs repeat only when replace is set. The caller guarantees that most possible pairs are
    unobserved, so draws are accepted at a steady rate and the loop ends without a bound on attempts.
    """
    picks: list[tuple[int, int]] = []
    seen: set = set()
    while len(picks) < count:
        for src_idx, dest_idx in np_random.randint(0, len(known_nodes), size=(count, 2)):
            pair = (known_nodes[src_idx], known_nodes[dest_idx])
            if (pair[0] == pair[1] and not allow_self_pairs) or pair in observed or (not replace and pair in seen):
                continue
            picks.append(pair)
            seen.add(pair)
            if len(picks) == count:
                break
    return picks


def sample_negative(negative_num: int) -> tuple[np_ndarray, np_ndarray]:
    """
    Samples negative (source, destination) pairs strictly outside observed interactions in all_edges.
    Prefers distinct endpoints when unobserved distinct pairs exist; returns empty arrays only when every
    possible pair among known nodes has already been observed. Pairs differ from one another unless fewer unobserved
    pairs exist than requested. Unobserved pairs are listed only when they are no more numerous than the observed pairs
    already held; otherwise they are drawn at random with observed pairs rejected, so memory never grows with the
    square of the node count.
    """
    if negative_num <= 0:
        return np_empty(0, dtype=int), np_empty(0, dtype=int)
    all_edges = query_module_tgn.get("all_edges", set())
    known_nodes = sorted({int(node) for src, dest in all_edges for node in (src, dest)})
    node_count = len(known_nodes)
    observed_distinct = sum(1 for src, dest in all_edges if src != dest)
    allow_self_pairs = node_count * (node_count - 1) <= observed_distinct
    if allow_self_pairs:
        unobserved_total = node_count * node_count - len(all_edges)
    else:
        unobserved_total = node_count * (node_count - 1) - observed_distinct
    if unobserved_total <= 0:
        return np_empty(0, dtype=int), np_empty(0, dtype=int)
    replace = unobserved_total < negative_num
    if unobserved_total <= len(all_edges):
        candidates = [(u, v) for u in known_nodes for v in known_nodes if (allow_self_pairs or u != v) and (u, v) not in all_edges]
        picks = [candidates[idx] for idx in np_random.choice(len(candidates), negative_num, replace=replace)]
    else:
        picks = draw_unobserved_pairs(known_nodes, all_edges, negative_num, allow_self_pairs, replace)
    neg_sources = np_array([pair[0] for pair in picks], dtype=int)
    neg_destinations = np_array([pair[1] for pair in picks], dtype=int)
    return neg_sources, neg_destinations


def binary_precision(true_label: np_ndarray, pred_score: np_ndarray) -> float:
    """Computes positive predictive value TP / (TP + FP), returning 0.0 when no positive predictions are made."""
    if len(true_label) == 0:
        return 0.0
    pred_positive = pred_score > 0.5
    true_positive = np_rint(true_label) == 1
    tp = int(np_sum(pred_positive & true_positive))
    fp = int(np_sum(pred_positive & ~true_positive))
    denom = tp + fp
    precision = (tp / denom) if denom > 0 else 0.0
    return float(precision)


def update_mode_reset_grads_check_dims() -> bool:
    if query_module_tgn.get("tgn_mode", INITIAL_TGN_MODE) == TGNMode.Train:
        # set training mode
        tgn_model.train()
        tgn_head.train()

        tgn_optimizer.zero_grad()
    else:
        tgn_model.eval()
        tgn_head.eval()

    # Batch boundary: the previous batch was backpropagated or only evaluated, so stored memory and pending messages
    # keep their values but drop its autograd history in either mode.
    tgn_model.detach_tensor_grads()

    sources = query_module_tgn_batch.get("sources", np_empty(0, dtype=int))
    destinations = query_module_tgn_batch.get("destinations", np_empty(0, dtype=int))
    timestamps = query_module_tgn_batch.get("timestamps", np_empty(0, dtype=int))
    edge_idxs = query_module_tgn_batch.get("edge_idxs", np_empty(0, dtype=int))
    edge_features = query_module_tgn_batch.get("edge_features", {})
    labels = query_module_tgn_batch.get("labels", np_empty((0, 2), dtype=float))
    label_mask = query_module_tgn_batch.get("label_mask", np_empty((0, 2), dtype=bool))
    assert (
        len(sources) == len(destinations) == len(timestamps) == len(edge_features) == len(edge_idxs) == len(labels) == len(label_mask)
    ), "Batch size training error"
    return False


def update_embeddings(
    embeddings_source: np_ndarray,
    embeddings_dest: np_ndarray,
    sources: np_ndarray,
    destinations: np_ndarray,
    timestamps: np_ndarray,
) -> bool:
    all_embeddings = query_module_tgn.get("all_embeddings", {})
    all_stamps = query_module_tgn.setdefault("all_embedding_timestamps", {})
    for i in range(len(sources)):
        stamp = (int(timestamps[i]), i)
        src_node = int(sources[i])
        if src_node not in all_stamps or stamp >= all_stamps[src_node]:
            all_embeddings[src_node] = embeddings_source[i]
            all_stamps[src_node] = stamp
        dest_node = int(destinations[i])
        if dest_node not in all_stamps or stamp >= all_stamps[dest_node]:
            all_embeddings[dest_node] = embeddings_dest[i]
            all_stamps[dest_node] = stamp
    return False


#
# Batch processing - self_supervised
#
def process_batch_self_supervised() -> float:
    """
    Uses sources, destinations, timestamps, edge_features and node_features from transactions.
    It is possible that current_batch_size is not always consistent, but it is always greater than minimum required.
    """
    # do all necessary checks and updates of gradients
    update_mode_reset_grads_check_dims()

    sources = query_module_tgn_batch.get("sources", np_empty(0, dtype=int))
    destinations = query_module_tgn_batch.get("destinations", np_empty(0, dtype=int))
    timestamps = query_module_tgn_batch.get("timestamps", np_empty(0, dtype=int))
    edge_idxs = query_module_tgn_batch.get("edge_idxs", np_empty(0, dtype=int))
    node_features = query_module_tgn_batch.get("node_features", {})
    edge_features = query_module_tgn_batch.get("edge_features", {})

    current_batch_size = len(sources)
    negative_src, negative_dest = sample_negative(current_batch_size)
    neg_count = len(negative_src)

    graph_data = (
        sources,
        destinations,
        negative_src,
        negative_dest,
        timestamps,
        edge_idxs,
        edge_features,
        node_features,
    )

    embeddings, embeddings_negative = tgn_model(graph_data)

    embeddings_source = embeddings[:current_batch_size]
    embeddings_dest = embeddings[current_batch_size:]

    if neg_count > 0:
        embeddings_source_neg = embeddings_negative[:neg_count]
        embeddings_dest_neg = embeddings_negative[neg_count:]
        src_embeddings, dest_embeddings = (
            torch_cat([embeddings_source, embeddings_source_neg], dim=0),
            torch_cat([embeddings_dest, embeddings_dest_neg], dim=0),
        )
        score = get_link_score(src_embeddings, dest_embeddings)
        pos_score = score[:current_batch_size]
        neg_score = score[current_batch_size:]
        pos_prob, neg_prob = pos_score.sigmoid(), neg_score.sigmoid()
    else:
        pos_score = get_link_score(embeddings_source, embeddings_dest)
        pos_prob = pos_score.sigmoid()
        neg_prob = pos_prob[:0]

    if query_module_tgn.get("tgn_mode", INITIAL_TGN_MODE) == TGNMode.Train:
        pos_label = torch_ones(current_batch_size, dtype=torch_float, device=tgn_device)
        loss = PREDICTION_LOSS(pos_prob.reshape((-1,)), pos_label)
        if neg_count > 0:
            neg_label = torch_zeros(neg_count, dtype=torch_float, device=tgn_device)
            loss = loss + PREDICTION_LOSS(neg_prob.reshape((-1,)), neg_label)

        loss.backward()
        tgn_optimizer.step()
        query_module_tgn.get("m_loss", []).append(loss.item())
    pos_prob_cpu = pos_prob.reshape((-1,)).detach().cpu()
    neg_prob_cpu = neg_prob.reshape((-1,)).detach().cpu()
    print(
        "POS PROB | NEG PROB",
        pos_prob_cpu,
        neg_prob_cpu,
    )
    pred_score = np_concatenate(
        [
            pos_prob_cpu.numpy(),
            neg_prob_cpu.numpy(),
        ]
    )
    true_label = np_concatenate([np_ones(current_batch_size), np_zeros(neg_count)])
    precision = binary_precision(true_label, pred_score)

    # update embeddings to the newest ones that we can return on caller request
    update_embeddings(
        embeddings_source.detach().cpu().numpy(),
        embeddings_dest.detach().cpu().numpy(),
        sources,
        destinations,
        timestamps,
    )

    return precision


#
# Training - supervised
#


def process_batch_supervised() -> float:
    # do all necessary checks and updates of gradients
    update_mode_reset_grads_check_dims()

    sources = query_module_tgn_batch.get("sources", np_empty(0, dtype=int))
    destinations = query_module_tgn_batch.get("destinations", np_empty(0, dtype=int))
    timestamps = query_module_tgn_batch.get("timestamps", np_empty(0, dtype=int))
    edge_idxs = query_module_tgn_batch.get("edge_idxs", np_empty(0, dtype=int))
    node_features = query_module_tgn_batch.get("node_features", {})
    edge_features = query_module_tgn_batch.get("edge_features", {})
    labels = query_module_tgn_batch.get("labels", np_empty((0, 2), dtype=float))
    label_mask = query_module_tgn_batch.get("label_mask", np_empty((0, 2), dtype=bool))

    current_batch_size = len(sources)

    graph_data = (
        sources,
        destinations,
        timestamps,
        edge_idxs,
        edge_features,
        node_features,
    )

    embeddings = tgn_model(graph_data)

    embeddings_source = embeddings[:current_batch_size]
    embeddings_dest = embeddings[current_batch_size:]

    x = torch_cat([embeddings_source, embeddings_dest], dim=0)  # along rows

    # head output (2 * batch, 1) -> (2 * batch,); only the final channel axis is removed, so a one-edge batch keeps
    # its batch axis through metrics and loss
    score = tgn_head(x).squeeze(dim=-1)

    src_score = score[:current_batch_size]
    dest_score = score[current_batch_size:]

    src_prob, dest_prob = src_score.sigmoid(), dest_score.sigmoid()

    pred_score = np_concatenate(
        [
            src_prob.reshape((-1,)).detach().cpu().numpy(),
            dest_prob.reshape((-1,)).detach().cpu().numpy(),
        ]
    )
    true_label = np_concatenate([np_array(labels[:, 0], dtype=float), np_array(labels[:, 1], dtype=float)])
    observed_mask = np_concatenate([np_array(label_mask[:, 0], dtype=bool), np_array(label_mask[:, 1], dtype=bool)])
    precision = binary_precision(true_label[observed_mask], pred_score[observed_mask]) if bool(observed_mask.any()) else 0.0

    # update embeddings to newest ones that we can return on caller request
    update_embeddings(
        embeddings_source.detach().cpu().numpy(),
        embeddings_dest.detach().cpu().numpy(),
        sources,
        destinations,
        timestamps,
    )

    if query_module_tgn.get("tgn_mode", INITIAL_TGN_MODE) == TGNMode.Eval or not bool(observed_mask.any()):
        return precision

    all_probs = torch_cat([src_prob.reshape((-1,)), dest_prob.reshape((-1,))], dim=0)
    observed_positions = torch_tensor([idx for idx, flag in enumerate(observed_mask.tolist()) if flag], device=tgn_device)
    observed_targets = torch_tensor(true_label[observed_mask], dtype=torch_float, device=tgn_device)

    loss = PREDICTION_LOSS(all_probs[observed_positions], observed_targets)
    loss.backward()
    tgn_optimizer.step()
    query_module_tgn.get("m_loss", []).append(loss.item())

    return precision


def create_torch_tensor(properties, feature_property: str, num_features: int) -> torch_Tensor:
    """
    Converts one graph object's feature property into a feature vector of the configured width. An absent property
    is sampled uniformly from [0, 1); a present property must hold exactly num_features numeric values.
    """
    if feature_property in properties:
        np_feature = np_array(properties.get(feature_property, ()), dtype=float)
    else:
        np_feature = np_random.uniform(0, 1, num_features)  # uniformly sample features from 0 to 1
    if np_feature.shape != (num_features,):
        raise ValueError(
            f"Feature property '{feature_property}' must hold {num_features} values; received shape {np_feature.shape}"
        )
    computed_return_value = torch_tensor(
        np_feature,
        requires_grad=True,
        device=tgn_device,
        dtype=torch_float,
    )
    return computed_return_value


def parse_supervised_label(raw_label, label_property: str) -> tuple[float, bool]:
    """
    Validates one node's supervised binary label. Missing labels return (0.0, False);
    present labels must be numeric 0 or 1 and return (value, True).
    """
    if raw_label is None:
        return 0.0, False
    if isinstance(raw_label, bool) or not isinstance(raw_label, (int, float)):
        raise ValueError(f"Label property '{label_property}' must be 0 or 1; received {raw_label!r}")
    label_value = float(raw_label)
    if label_value not in (0.0, 1.0):
        raise ValueError(f"Label property '{label_property}' must be 0 or 1; received {raw_label!r}")
    return label_value, True


def parse_mgp_edges_into_tgn_batch(edges: mgp_List[mgp_Edge]) -> dict:
    """
    Admits edges into the pending batch. Every edge is converted and its features, labels, and uniqueness validated
    first; the pending batch and the negative-sampling edge set change only after the whole list is admitted, and each
    batch array grows by one concatenation per call. The edge ID is the event timestamp.
    """
    objects_properties = query_module_tgn.get("memgraph_objects_properties", {})
    node_features_property = objects_properties.get(MemgraphObjectsProperties.NODE_FEATURES_PROPERTY, "")
    edge_features_property = objects_properties.get(MemgraphObjectsProperties.EDGE_FEATURES_PROPERTY, "")
    node_label_property = objects_properties.get(MemgraphObjectsProperties.NODE_LABELS_PROPERTY, "")
    config = query_module_tgn.get("config", {})
    num_node_features = config.get(TGNParameters.NUM_NODE_FEATURES, 0)
    num_edge_features = config.get(TGNParameters.NUM_EDGE_FEATURES, 0)
    is_supervised = query_module_tgn.get("learning_type", DEFAULT_LEARNING_TYPE) == LearningType.Supervised
    pending_edge_ids = set(query_module_tgn_batch.get("edge_features", {}).keys())

    sources: list[int] = []
    destinations: list[int] = []
    edge_idxs: list[int] = []
    labels: list[list[float]] = []
    label_mask: list[list[bool]] = []
    node_features: dict[int, torch_Tensor] = {}
    edge_features: dict[int, torch_Tensor] = {}
    for edge in edges:
        source = edge.from_vertex
        dest = edge.to_vertex
        src_id = int(source.id)
        dest_id = int(dest.id)
        edge_idx = int(edge.id)
        if edge_idx in edge_features or edge_idx in pending_edge_ids:
            raise ValueError(f"Duplicate edge ID {edge_idx} in pending TGN batch.")

        node_features[src_id] = create_torch_tensor(source.properties, node_features_property, num_node_features)
        node_features[dest_id] = create_torch_tensor(dest.properties, node_features_property, num_node_features)
        edge_features[edge_idx] = create_torch_tensor(edge.properties, edge_features_property, num_edge_features)

        if is_supervised:
            src_label, src_present = parse_supervised_label(source.properties.get(node_label_property, None), node_label_property)
            dest_label, dest_present = parse_supervised_label(dest.properties.get(node_label_property, None), node_label_property)
        else:
            src_label, src_present = 0.0, False
            dest_label, dest_present = 0.0, False

        sources.append(src_id)
        destinations.append(dest_id)
        edge_idxs.append(edge_idx)
        labels.append([src_label, dest_label])
        label_mask.append([src_present, dest_present])

    # every edge is admitted: commit the batch in one step
    # the edge set is also used later for negative sampling
    query_module_tgn.get("all_edges", set()).update(zip(sources, destinations, strict=True))
    query_module_tgn_batch.get("node_features", {}).update(node_features)
    query_module_tgn_batch.get("edge_features", {}).update(edge_features)
    batch_sources = np_concatenate(
        [
            query_module_tgn_batch.get("sources", np_empty(0, dtype=int)),
            np_array(sources, dtype=int),
        ]
    )
    query_module_tgn_batch["sources"] = batch_sources
    query_module_tgn_batch["destinations"] = np_concatenate(
        [
            query_module_tgn_batch.get("destinations", np_empty(0, dtype=int)),
            np_array(destinations, dtype=int),
        ]
    )
    query_module_tgn_batch["timestamps"] = np_concatenate(
        [
            query_module_tgn_batch.get("timestamps", np_empty(0, dtype=int)),
            np_array(edge_idxs, dtype=int),
        ]
    )
    query_module_tgn_batch["edge_idxs"] = np_concatenate(
        [
            query_module_tgn_batch.get("edge_idxs", np_empty(0, dtype=int)),
            np_array(edge_idxs, dtype=int),
        ]
    )
    query_module_tgn_batch["labels"] = np_concatenate(
        [
            query_module_tgn_batch.get("labels", np_empty((0, 2), dtype=float)),
            np_array(labels, dtype=float).reshape((-1, 2)),
        ]
    )
    query_module_tgn_batch["label_mask"] = np_concatenate(
        [
            query_module_tgn_batch.get("label_mask", np_empty((0, 2), dtype=bool)),
            np_array(label_mask, dtype=bool).reshape((-1, 2)),
        ]
    )
    query_module_tgn_batch["current_batch_size"] = len(batch_sources)
    return query_module_tgn_batch


def reset_tgn_batch(batch_size: int) -> bool:
    global query_module_tgn_batch
    query_module_tgn_batch = {
        "current_batch_size": 0,
        "sources": np_empty(0, dtype=int),
        "destinations": np_empty(0, dtype=int),
        "timestamps": np_empty(0, dtype=int),
        "edge_idxs": np_empty(0, dtype=int),
        "node_features": {},
        "edge_features": {},
        "batch_size": batch_size,
        "labels": np_empty((0, 2), dtype=float),
        "label_mask": np_empty((0, 2), dtype=bool),
    }
    return False


def reset_tgn() -> bool:
    """
    Re-establishes the state set_params creates from the admitted parameters: a newly constructed model, head and
    optimizer; empty memory, message store and temporal neighborhood; no embeddings, edges, results or train/eval
    split; epoch counting from the start in Train mode; and an empty batch of the configured batch size.
    """
    initialize_tgn(query_module_tgn.get("admitted_params", {}))
    return False


def process_epoch_batch() -> mgp_Record:
    batch_start_time = time_time()
    precision = (
        process_batch_self_supervised()
        if query_module_tgn.get("learning_type", DEFAULT_LEARNING_TYPE) == LearningType.SelfSupervised
        else process_batch_supervised()
    )
    batch_process_time = time_time() - batch_start_time

    record = mgp_Record(
        epoch_num=get_current_epoch(),
        batch_num=get_current_batch() + 1,  # this is a new record batch
        batch_process_time=round(batch_process_time, 2),
        precision=round(precision, 2),
        batch_type=query_module_tgn.get("tgn_mode", INITIAL_TGN_MODE).name,
    )

    # add same logging as in core
    print(
        f"EPOCH {get_current_epoch()} || BATCH {get_current_batch()}, | batch_process_time="
        f"{batch_process_time}  | precision={precision}"
    )

    return record


def process_pending_batch() -> bool:
    """
    Processes the pending batch in the current mode and records its result. The pending batch is consumed whether
    processing succeeds or raises, so a rejected batch is never merged into the next one.
    """
    batch_size = query_module_tgn_batch.get("batch_size", 0)
    try:
        # this is just check if we have initialized list to save records of batches for training or evaluation
        if get_current_epoch() not in query_module_tgn.get("results_per_epochs", {}):
            initialize_results_per_epoch(get_current_epoch())

        # process epoch in self_supervised or supervised mode in a given mode which
        # can be "train" or "eval"
        batch_result_record = process_epoch_batch()
        append_batch_record_curr_epoch(get_current_epoch(), batch_result_record)
    finally:
        reset_tgn_batch(batch_size=batch_size)
    return False


def train_eval_epochs(num_epochs: int, train_edges: list[mgp_Edge], eval_edges: list[mgp_Edge]) -> bool:
    batch_size = query_module_tgn_batch.get("batch_size", 0)
    if batch_size < 1:
        raise ValueError(f"batch_size must be positive, received {batch_size}")
    num_train_edges = len(train_edges)
    num_train_batches = ceil(num_train_edges / batch_size)

    num_eval_edges = len(eval_edges)
    num_eval_batches = ceil(num_eval_edges / batch_size)

    for _ in range(num_epochs):
        # update global epoch counter
        update_epoch_counter()

        # initialize container for current epochs where we save records for
        # precision results and batch processing time
        initialize_results_per_epoch(get_current_epoch())

        # on every epoch training tgn should have clean state,
        # although we update parameters, memory should be empty,
        # temporal neighborhood should be empty and message store should be empty
        # because if it isn't we have problem with information leakage from future
        # to current training samples
        tgn_model.init_memory()
        tgn_model.init_temporal_neighborhood()
        tgn_model.init_message_store()
        tgn_model.init_features()

        query_module_tgn["all_edges"] = set()
        query_module_tgn["all_embeddings"] = {}
        query_module_tgn["all_embedding_timestamps"] = {}
        query_module_tgn["m_loss"] = []

        reset_tgn_batch(batch_size=batch_size)

        # when we update here tgn_mode, later when we call process_batch_self_supervised
        # it will change tgn mode to .train() so no worries
        query_module_tgn["tgn_mode"] = TGNMode.Train

        for i in range(num_train_batches):
            # sample edges we need
            start_index_train_batch = i * batch_size
            end_index_train_batch = min((i + 1) * batch_size, num_train_edges)
            current_edges_batch = train_edges[start_index_train_batch:end_index_train_batch]

            # prepare batch, then process and consume it
            parse_mgp_edges_into_tgn_batch(current_edges_batch)
            process_pending_batch()

        # here we need to change mode to eval
        # also later when we call process_batch_self_supervised
        # it will change tgn mode to .eval()
        query_module_tgn["tgn_mode"] = TGNMode.Eval
        for i in range(num_eval_batches):
            # sample edges we need
            start_index_eval_batch = i * batch_size
            end_index_eval_batch = min((i + 1) * batch_size, num_eval_edges)
            current_edges_batch = eval_edges[start_index_eval_batch:end_index_eval_batch]
            # prepare batch, then process and consume it
            parse_mgp_edges_into_tgn_batch(current_edges_batch)
            process_pending_batch()
    return False


#####################################################

# all available read_procs


#####################################################
def predict_link_score(src: mgp_Vertex, dest: mgp_Vertex) -> mgp_Record:
    """
    If you were doing link prediction, with this function you can input some of your vertices, and get the predictions
    Be careful to input vertices in correct order (src->dest) otherwise you might get wrong prediction

    :params src: src vertex in prediction
    :params dest: dest vertex in prediction

    :return prediction: score between 0 and 1
    """
    if not is_tgn_initialized():
        raise RuntimeError("TGN is not initialized still. Call `set_params` function in order to initialize it.")
    if query_module_tgn.get("learning_type", DEFAULT_LEARNING_TYPE) != LearningType.SelfSupervised:
        raise ValueError("Link scores require a TGN trained for self_supervised link prediction")

    config = query_module_tgn.get("config", {})
    embedding_dimension = config.get(TGNParameters.MEMORY_DIMENSION, 0) + config.get(TGNParameters.NUM_NODE_FEATURES, 0)
    all_embeddings = query_module_tgn.get("all_embeddings", {})
    endpoint_embeddings: list[torch_Tensor] = []
    for role, vertex in (("source", src), ("destination", dest)):
        embedding = np_array(all_embeddings.get(int(vertex.id), np_empty(0)), dtype=float)
        if embedding.shape != (embedding_dimension,):
            raise ValueError(
                f"No {role} embedding of dimension {embedding_dimension} for vertex {vertex.id}; found shape {embedding.shape}"
            )
        endpoint_embeddings.append(torch_tensor(embedding, device=tgn_device, dtype=torch_float).reshape(1, -1))

    with torch_no_grad():
        # column concatenation, then the same probability transform the self-supervised learning path applies
        probability = get_link_score(endpoint_embeddings[0], endpoint_embeddings[1]).sigmoid()
    if probability.numel() != 1:
        raise ValueError(f"Link score must be a single value; received shape {tuple(probability.shape)}")
    prediction = float(probability.item())
    computed_return_value = mgp_Record(prediction=prediction)
    return computed_return_value


predict_link_score.__annotations__["return"] = mgp_Record(prediction=mgp_Number)
predict_link_score = mgp_read_proc(predict_link_score)


def train_and_eval(ctx: mgp_ProcCtx, num_epochs: int) -> list:
    """
    After calling this function from ctx we will get all edges currently in database, split them in ratio of
    train and eval edges if function set_mode("eval") was called at some point and use training edges to train
    further TGN and eval edges to evaluate our model.

    If you didn't call function set_mode("eval"), you won't be able to do train and eval.

    :param num_epochs: number of epochs used for training and evaluation
    :train_eval_percent_split: dataset split ratio on train and eval


    :return: mgp.Record(): empty record if everything was fine
    """

    if not is_tgn_initialized():
        raise RuntimeError("TGN is not initialized still. Call `set_params` function in order to initialize it.")

    vertices = ctx.graph.vertices
    curr_all_edges = []
    for vertex in vertices:
        curr_all_edges.extend(list(vertex.out_edges))

    curr_all_edges = sorted(curr_all_edges, key=lambda x: x.id)

    # note: if you didn't call mode switch to eval, you can't
    # still do epoch training
    train_eval_index_split = query_module_tgn.get("train_eval_index_split", 0)
    if train_eval_index_split == 0:
        raise RuntimeError("Can't call train and eval if you didn't change TGN mode to 'eval'")

    train_eval_epochs(
        num_epochs=num_epochs,
        train_edges=curr_all_edges[:train_eval_index_split],
        eval_edges=curr_all_edges[train_eval_index_split:],
    )
    # get all records for every epoch and every batch inside it as results
    computed_return_value = get_output_records()
    return computed_return_value


train_and_eval.__annotations__["return"] = mgp_Record(
    epoch_num=mgp_Number,
    batch_num=mgp_Number,
    batch_process_time=mgp_Number,
    precision=mgp_Number,
    batch_type=str,
)
train_and_eval = mgp_read_proc(train_and_eval)


def get_results() -> list:
    """
    This method returns all results from training and evaluation on all epochs

    :return: mgp.Record(): List of records of training and evaluation stats

    """
    # get all records for every epoch and every batch inside it as results
    if not is_tgn_initialized():
        raise RuntimeError("TGN is not initialized still. Call `set_params` function in order to initialize it.")

    computed_return_value = get_output_records()
    return computed_return_value


get_results.__annotations__["return"] = mgp_Record(
    epoch_num=mgp_Number,
    batch_num=mgp_Number,
    batch_process_time=mgp_Number,
    precision=mgp_Number,
    batch_type=str,
)
get_results = mgp_read_proc(get_results)


def set_eval() -> mgp_Record:
    """
    Purpose of this function is to switch mode from "train" to "eval" at some point during your stream.
    At that point, we will save current edge count, and this information will later be used in function
    `train_and_eval` to split edges from Memgraph in train and eval set

    Training edges still buffered in a partial batch are first processed as a final training batch, so every edge
    received before the switch is trained on and every later edge is evaluated.

    :return: mgp.Record(): empty record if everything was fine
    """
    if not is_tgn_initialized():
        raise RuntimeError("TGN is not initialized still. Call `set_params` function in order to initialize it.")

    if query_module_tgn.get("tgn_mode", INITIAL_TGN_MODE) == TGNMode.Train:
        if query_module_tgn_batch.get("current_batch_size", 0) > 0:
            process_pending_batch()
        query_module_tgn["train_eval_index_split"] = query_module_tgn.get("global_edge_count", 0)
        query_module_tgn["tgn_mode"] = TGNMode.Eval

    computed_return_value = mgp_Record(message="TGN mode changed to 'eval'.")
    return computed_return_value


set_eval.__annotations__["return"] = mgp_Record(message=str)
set_eval = mgp_read_proc(set_eval)


def revert_from_database(ctx: mgp_ProcCtx) -> mgp_Record:
    """
    todo implement
    Revert from database and potential file in var/log/ to which we can save params
    """
    raise NotImplementedError("You can check what is implemented at our docs page: https://memgraph.com/docs/mage")


revert_from_database.__annotations__["return"] = mgp_Record()
revert_from_database = mgp_read_proc(revert_from_database)


def save_tgn_params(ctx: mgp_ProcCtx) -> mgp_Record:
    """
    todo implement
    After every batch we could add saving params as checkpoints to var/log/memgraph
    This is how it is done usually in ML
    """
    raise NotImplementedError("You can check what is implemented at our docs page: https://memgraph.com/docs/mage")


save_tgn_params.__annotations__["return"] = mgp_Record()
save_tgn_params = mgp_read_proc(save_tgn_params)


def reset() -> mgp_Record:
    """
    Resets TGN to the state `set_params` establishes from its admitted parameters: newly initialized model and
    optimizer, empty temporal state, results and counters, Train mode and the configured batch size.
    """
    if not is_tgn_initialized():
        raise RuntimeError("TGN is not initialized still. Call `set_params` function in order to initialize it.")
    reset_tgn()
    computed_return_value = mgp_Record(message="Reset was successful.")
    return computed_return_value


reset.__annotations__["return"] = mgp_Record(message=str)
reset = mgp_read_proc(reset)


def get(ctx: mgp_ProcCtx) -> list:
    """
    Get all embeddings of nodes created by TGN. These are final embeddings, after num_layers of processing

    One note here: embeddings are not for same timestamp, since one node could have last interaction at time
    t1 and current timestamp can be tn, where t1<tn

    We can't update embedding of node if it doesn't have any interactions, but we can update node's memory, so next
    time it appears in some interaction event, it won't suffer from memory staleness problem as mentioned in original
    paper

    :param edges: list of edges to preprocess, and if current batch size is big enough use for training or evaluation

    :return: mgp.Record(): empty record if everything was fine
    """
    if not is_tgn_initialized():
        raise RuntimeError("TGN is not initialized still. Call `set_params` function in order to initialize it.")

    embeddings_dict = {}

    for node_id, embedding in query_module_tgn.get("all_embeddings", {}).items():
        embeddings_dict[node_id] = [float(e) for e in embedding]

    computed_return_value = [
        mgp_Record(node=ctx.graph.get_vertex_by_id(node_id), embedding=embedding) for node_id, embedding in embeddings_dict.items()
    ]
    return computed_return_value


get.__annotations__["return"] = mgp_Record(node=mgp_Vertex, embedding=mgp_List[float])
get = mgp_read_proc(get)


def update(edges: mgp_List[mgp_Edge]) -> mgp_Record:
    (
        "\n    Purpose of following function is to process edges which are created in Memgraph, and ge"  # Continue literal.
        "t features from\n    nodes or edges if they are present and save all that data so when batch "  # Continue literal.
        'is greater than\n    predefined size `batch_size` saved in object `query_mode_tgn` "set_param'  # Continue literal.
        's",\n    this function will call training on those edges of TGN module. This represents one b'  # Continue literal.
        'atch\n    and until you call tgn.set_mode("eval") all those edges will be used as training ed'  # Continue literal.
        'ges.\n\n    If you have a stream of data and you expect let\'s say 20000 edges, you can "split"'  # Continue literal.
        ' your stream of data\n    in "train" set and "eval" set by calling method tgn.set_mode("eval"'  # Continue literal.
        ").\n\n\n    Once again you should not call this function yourself but set trigger\n    on --> CR"  # Continue literal.
        "EATE event (edge create event), and Memgraph will give edges as input\n\n    Your toy example "  # Continue literal.
        "could look like following\n\n    CREATE INDEX ON :User(id);\n    CREATE INDEX ON :Item(id);\n   "  # Continue literal.
        ' CALL tgn.set_params("self_supervised", 200, 2, "graph_attn", 100, 100, 20, 20, 100, 10, "id'  # Continue literal.
        'entity", "last", "gru", 1) YIELD *;\n    MERGE (a:User {id: \'A1BHUGKLYW6H7V\', profile_name:\'P'  # Continue literal.
        ". Lecuyer'}) MERGE (b:Item {id: 'B0007MCVQ2'}) MERGE (a)-[:REVIEWED { features: [161.0,..., "  # Continue literal.
        '0.9238], ...}]->(b);\n    Here create more edges\n    CALL tgn.set_mode("eval") YIELD *;\n    H'  # Continue literal.
        "ere create some edges used for evaluation\n    CALL tgn.train_and_eval(5) YIELD * RETURN *;\n\n"  # Continue literal.
        '    This way all edges **until** you call `CALL tgn.set_mode("eval") YIELD *;` will be used '  # Continue literal.
        "for **training**,\n    and all edges after such call will be used for **evaluation**.\n\n    Af"  # Continue literal.
        "ter you make a query `CALL tgn.train_and_eval(5) YIELD * RETURN *;`, we will get all edges f"  # Continue literal.
        'rom our database,\n    and because you called tgn.set_mode("eval") at some point, we save at '  # Continue literal.
        "which point it happened at we will split\n    train and eval edges in same manner.\n\n    :para"  # Continue literal.
        "m edges: list of edges to preprocess, and if current batch size is big enough use for traini"  # Continue literal.
        "ng or evaluation\n\n    :return: mgp.Record(): empty record if everything was fine\n"
    )
    if not is_tgn_initialized():
        raise RuntimeError("TGN is not initialized still. Call `set_params` function in order to initialize it.")

    # we update our batch with current edges; nothing changes unless every edge is admitted
    parse_mgp_edges_into_tgn_batch(edges)

    # we track number of edges so set_eval can record the train/eval split
    set_global_edge_count(query_module_tgn.get("global_edge_count", 0) + len(edges))

    # if batch is still not full, we don't go to "train" or "eval" of TGN
    if query_module_tgn_batch.get("current_batch_size", 0) < query_module_tgn_batch.get("batch_size", 0):
        computed_return_value = mgp_Record()
        return computed_return_value

    process_pending_batch()

    computed_return_value = mgp_Record()
    return computed_return_value


update.__annotations__["return"] = mgp_Record()
update = mgp_read_proc(update)


def set_params(
    params: mgp_Map,
) -> mgp_Record:
    (
        "\n    With following function you can define parameters used in TGN, as well as what kind of "  # Continue literal.
        'learning you want\n    to do with TGN module.\n\n    If you set TGN to "self_supervised" mode, '  # Continue literal.
        'it will try to predict new edges, and with "supervised" mode it will try\n    to predict labe'  # Continue literal.
        "ls\n    How to call this method:\n        CALL tgn.set_params({learning_type:'self_supervised'"  # Continue literal.
        ", batch_size:200, num_of_layers:2, layer_type:'graph_attn', memory_dimension:20, time_dimens"  # Continue literal.
        "ion:50, num_edge_features:20,\n        num_node_features:20, message_dimension:100, num_neigh"  # Continue literal.
        "bors:15, edge_message_function_type:'identity',message_aggregator_type:'last', memory_update"  # Continue literal.
        "r_type:'gru', num_attention_heads:1});\n    Warning: Every time you call this function, old T"  # Continue literal.
        "GN object is cleared and process of learning params is\n    restarted\n\n    :param params: Dic"  # Continue literal.
        't containing following keys:\n        learning_type: "self_supervised" or "supervised" depend'  # Continue literal.
        "ing on if you want to predict edges or node labels\n        batch_size: size of batch to proc"  # Continue literal.
        "ess by TGN, recommended size 200\n        num_of_layers: number of layers of graph neural net"  # Continue literal.
        'work, 2 is optimal size, GNNs perform worse with bigger size\n        layer_type: "graph_attn'  # Continue literal.
        '" or "graph_sum" layer type as defined in original paper\n        memory_dimension: dimension'  # Continue literal.
        ' of memory tensor of each node\n        time_dimension: dimension of time vector from "time2v'  # Continue literal.
        'ec" paper\n        num_edge_features: number of edge features we will use from each edge\n    '  # Continue literal.
        "    num_node_features: number of expected node features\n        message_dimension: dimension"  # Continue literal.
        " of message, only used if you use MLP as message function type, otherwise ignored\n        nu"  # Continue literal.
        "m_neighbors: number of sampled neighbors\n        edge_message_function_type: message functio"  # Continue literal.
        'n type, "identity" for concatenation or "mlp" for projection\n        message_aggregator_type'  # Continue literal.
        ': message aggregator type, "mean" or "last"\n        memory_updater_type: memory updater type'  # Continue literal.
        ', "gru" or "rnn"\n        [optional] num_attention_heads: number of attention heads used if *'  # Continue literal.
        '*only** if you define "graph_attn" as layer type\n        [optional] learning_rate: learning '  # Continue literal.
        "rate for optimizer\n        [optional] weight_decay: weight decay used in optimizer\n        ["  # Continue literal.
        "optional] device_type: type of device you want to use for training - cuda or cpu\n        [op"  # Continue literal.
        "tional] node_features_property: name of features property on nodes from which we read featur"  # Continue literal.
        "es\n        [optional] edge_features_property: name of features property on edges from which "  # Continue literal.
        "we read features\n        [optional] node_label_property: name of label property on nodes fro"  # Continue literal.
        "m which we read features\n\n    :return: mgp.Record(): empty record if everything was fine\n"
    )
    raw_params = dict(params)
    unknown_keys = sorted(key for key in raw_params if key not in DEFAULT_VALUES)
    if unknown_keys:
        raise ValueError(f"Unknown TGN parameter(s): {', '.join(unknown_keys)}")
    merged_params = {**DEFAULT_VALUES, **raw_params}  # override any default parameters
    print(merged_params)
    # every defined parameter must be present and hold its declared type (bool is not int)
    correctly_typed = all(
        name in merged_params
        and isinstance(merged_params.get(name, expected_type()), expected_type)
        and (not isinstance(merged_params.get(name), bool) if expected_type is int else True)
        for name, expected_type in DEFINED_INPUT_TYPES.items()
    )
    if not correctly_typed:
        raise TypeError(f"Input dictionary is not correctly typed. Expected following types {DEFINED_INPUT_TYPES}.")

    initialize_tgn(merged_params)

    computed_return_value = mgp_Record()
    return computed_return_value


set_params.__annotations__["return"] = mgp_Record()
set_params = mgp_read_proc(set_params)


def initialize_tgn(params: dict) -> bool:
    """
    Establishes a new TGN, head, optimizer, empty stream state and empty batch from correctly typed parameters.
    Nothing changes unless the whole configuration is admitted.
    """
    learning_type: str = params.get(OtherProperties.LEARNING_TYPE, "")
    batch_size: int = params.get(OtherProperties.BATCH_SIZE, 0)
    if isinstance(batch_size, bool) or not isinstance(batch_size, int) or batch_size < 1:
        raise ValueError(f"batch_size must be a positive integer, received {batch_size!r}")

    positive_int_keys = (
        TGNParameters.NUM_OF_LAYERS,
        TGNParameters.MEMORY_DIMENSION,
        TGNParameters.TIME_DIMENSION,
        TGNParameters.NUM_EDGE_FEATURES,
        TGNParameters.NUM_NODE_FEATURES,
        TGNParameters.MESSAGE_DIMENSION,
        TGNParameters.NUM_NEIGHBORS,
    )
    for key in positive_int_keys:
        val = params.get(key, 0)
        if isinstance(val, bool) or not isinstance(val, int) or val < 1:
            raise ValueError(f"{key} must be a positive integer, received {val!r}")

    layer_type = get_tgn_layer_enum(params.get(TGNParameters.LAYER_TYPE, ""))
    tgn_config = {
        TGNParameters.NUM_OF_LAYERS: params.get(TGNParameters.NUM_OF_LAYERS, 0),
        TGNParameters.MEMORY_DIMENSION: params.get(TGNParameters.MEMORY_DIMENSION, 0),
        TGNParameters.TIME_DIMENSION: params.get(TGNParameters.TIME_DIMENSION, 0),
        TGNParameters.NUM_EDGE_FEATURES: params.get(TGNParameters.NUM_EDGE_FEATURES, 0),
        TGNParameters.NUM_NODE_FEATURES: params.get(TGNParameters.NUM_NODE_FEATURES, 0),
        TGNParameters.MESSAGE_DIMENSION: params.get(TGNParameters.MESSAGE_DIMENSION, 0),
        TGNParameters.NUM_NEIGHBORS: params.get(TGNParameters.NUM_NEIGHBORS, 0),
        TGNParameters.LAYER_TYPE: layer_type,
        TGNParameters.EDGE_FUNCTION_TYPE: get_edge_message_function_type(params.get(TGNParameters.EDGE_FUNCTION_TYPE, "")),
        TGNParameters.MESSAGE_AGGREGATOR_TYPE: get_message_aggregator_type(params.get(TGNParameters.MESSAGE_AGGREGATOR_TYPE, "")),
        TGNParameters.MEMORY_UPDATER_TYPE: get_memory_updater_type(params.get(TGNParameters.MEMORY_UPDATER_TYPE, "")),
    }
    memgraph_objects_property_config = {
        MemgraphObjectsProperties.NODE_FEATURES_PROPERTY: params.get(MemgraphObjectsProperties.NODE_FEATURES_PROPERTY, ""),
        MemgraphObjectsProperties.EDGE_FEATURES_PROPERTY: params.get(MemgraphObjectsProperties.EDGE_FEATURES_PROPERTY, ""),
        MemgraphObjectsProperties.NODE_LABELS_PROPERTY: params.get(MemgraphObjectsProperties.NODE_LABELS_PROPERTY, ""),
    }

    optimizer_config = {
        OptimizerParameters.LEARNING_RATE: params.get(OptimizerParameters.LEARNING_RATE, 0.0),
        OptimizerParameters.WEIGHT_DECAY: params.get(OptimizerParameters.WEIGHT_DECAY, 0.0),
    }
    # tgn params

    if layer_type == TGNLayerType.GraphAttentionEmbedding:
        tgn_config[TGNParameters.NUM_ATTENTION_HEADS] = params.get(TGNParameters.NUM_ATTENTION_HEADS, 1)

    # set learning type
    tgn_learning_type = get_learning_type(learning_type)
    tgn_device_type = get_device_type(params.get(OtherProperties.DEVICE_TYPE, ""))

    set_tgn(
        tgn_learning_type,
        tgn_device_type,
        tgn_config,
        optimizer_config,
        memgraph_objects_property_config,
        params,
    )
    reset_tgn_batch(batch_size)
    return False


#####################################

# helper functions


#####################################
def get_tgn_layer_enum(layer_type: str) -> TGNLayerType:
    if TGNLayerType(layer_type) is TGNLayerType.GraphAttentionEmbedding:
        return TGNLayerType.GraphAttentionEmbedding
    elif TGNLayerType(layer_type) is TGNLayerType.GraphSumEmbedding:
        return TGNLayerType.GraphSumEmbedding
    else:
        raise ValueError(f"Wrong layer type, expected {TGNLayerType.GraphAttentionEmbedding} or {TGNLayerType.GraphSumEmbedding} ")


def get_edge_message_function_type(message_function_type: str) -> MessageFunctionType:
    if MessageFunctionType(message_function_type) is MessageFunctionType.Identity:
        return MessageFunctionType.Identity
    elif MessageFunctionType(message_function_type) is MessageFunctionType.MLP:
        return MessageFunctionType.MLP
    else:
        raise ValueError(f"Wrong message function type, expected {MessageFunctionType.Identity} or {MessageFunctionType.MLP} ")


def get_message_aggregator_type(message_aggregator_type: str) -> MessageAggregatorType:
    if MessageAggregatorType(message_aggregator_type) is MessageAggregatorType.Mean:
        return MessageAggregatorType.Mean
    elif MessageAggregatorType(message_aggregator_type) is MessageAggregatorType.Last:
        return MessageAggregatorType.Last
    else:
        raise ValueError(f"Wrong message aggregator type, expected {MessageAggregatorType.Last} or {MessageAggregatorType.Mean} ")


def get_memory_updater_type(memory_updater_type: str) -> MemoryUpdaterType:
    if MemoryUpdaterType(memory_updater_type) is MemoryUpdaterType.GRU:
        return MemoryUpdaterType.GRU

    elif MemoryUpdaterType(memory_updater_type) is MemoryUpdaterType.RNN:
        return MemoryUpdaterType.RNN

    else:
        raise ValueError(f"Wrong memory updater type, expected {MemoryUpdaterType.GRU} or, {MemoryUpdaterType.RNN}")


def get_learning_type(learning_type: str) -> LearningType:
    if LearningType(learning_type) is LearningType.SelfSupervised:
        return LearningType.SelfSupervised

    elif LearningType(learning_type) is LearningType.Supervised:
        return LearningType.Supervised

    else:
        raise ValueError(f"Wrong learning type, expected {LearningType.Supervised} or, {LearningType.SelfSupervised}")


def get_device_type(device_type: str) -> DeviceType:
    if DeviceType(device_type) is DeviceType.CUDA:
        return DeviceType.CUDA

    elif DeviceType(device_type) is DeviceType.CPU:
        return DeviceType.CPU

    else:
        raise ValueError(f"Wrong device type, expected {DeviceType.CUDA} or, {DeviceType.CPU}")
