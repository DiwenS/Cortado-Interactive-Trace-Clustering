"""
Constrained clustering post-processing for Cortado variant clustering.

This module does not replace Cortado's original clustering algorithms.
Instead, it takes the clusters produced by the existing clustering pipeline
and applies user-defined constraints afterwards.

Supported constraints:
- must-link: variants in a pair must be placed in the same cluster.
- cannot-link: variants in a pair must not remain in the same cluster.

The implementation keeps the original input and output format:
List[List[Group]]

Post-processing strategy:
1. Must-link constraints merge the clusters that contain linked variants.
2. Cannot-link conflicts are repaired by moving one conflicting variant
   or must-link component to the most similar legal cluster.
3. If both candidate components have the same size, the component that is
   less similar to the remaining source cluster is moved.
4. If no legal target cluster exists, the moved component becomes a new
   singleton cluster.
5. A repair iteration limit prevents non-termination in complex cases.

The similarity used for reassignment is a lightweight heuristic based on
activity-label counts. It is only used for post-processing and does not
replace Cortado's original distance measure.
"""

from collections import Counter
from typing import Dict, List, Optional, Set, Tuple

from cortado_core.utils.split_graph import Group
from cache import cache_util


ConstraintPair = Tuple[int, int]


class ConstraintError(ValueError):
    pass


class UnionFind:
    def __init__(self, elements: List[int]):
        self.parent: Dict[int, int] = {element: element for element in elements}

    def find(self, element: int) -> int:
        if element not in self.parent:
            raise ConstraintError(f"Unknown variant bid in constraint: {element}")

        if self.parent[element] != element:
            self.parent[element] = self.find(self.parent[element])

        return self.parent[element]

    def union(self, left: int, right: int) -> None:
        root_left = self.find(left)
        root_right = self.find(right)

        if root_left != root_right:
            self.parent[root_right] = root_left


def apply_constraints(
    clusters: List[List[Group]],
    must_link: Optional[List[ConstraintPair]] = None,
    cannot_link: Optional[List[ConstraintPair]] = None,
) -> List[List[Group]]:
    """
    Apply must-link and cannot-link constraints after normal clustering.

    Input and output format stay the same:
    List[List[Group]]
    """

    must_link = _normalize_constraints(must_link)
    cannot_link = _normalize_constraints(cannot_link)

    if not must_link and not cannot_link:
        return clusters

    bid_clusters = _convert_group_clusters_to_bid_clusters(clusters)
    all_bids = [bid for cluster in bid_clusters for bid in cluster]

    _validate_constraint_bids(all_bids, must_link + cannot_link)
    _validate_no_direct_conflict(must_link, cannot_link)

    must_link_components = _build_must_link_components(all_bids, must_link)

    _validate_no_must_link_cannot_link_conflict(
        must_link_components=must_link_components,
        cannot_link=cannot_link,
    )

    clusters_after_must_link = _merge_clusters_by_must_link(
        bid_clusters=bid_clusters,
        group_clusters=clusters,
        must_link=must_link,
    )

    clusters_after_cannot_link = _repair_cannot_link_conflicts(
        clusters=clusters_after_must_link,
        must_link_components=must_link_components,
        cannot_link=cannot_link,
    )

    return [cluster for cluster in clusters_after_cannot_link if len(cluster) > 0]


def _normalize_constraints(
    constraints: Optional[List[ConstraintPair]],
) -> List[ConstraintPair]:
    if constraints is None:
        return []

    normalized = []

    for pair in constraints:
        if len(pair) != 2:
            raise ConstraintError(
                f"Invalid constraint {pair}. "
                f"Each constraint must contain exactly two variant bids."
            )

        left, right = pair
        left = int(left)
        right = int(right)

        if left == right:
            continue

        normalized.append((left, right))

    return normalized


def _convert_group_clusters_to_bid_clusters(
    clusters: List[List[Group]],
) -> List[List[int]]:
    bid_clusters = []

    for cluster in clusters:
        bid_cluster = []

        for group in cluster:
            bid, _ = cache_util.map_group_to_cached_variant(group)

            if bid is None:
                raise ConstraintError(
                    "Could not map clustered group back to cached variant."
                )

            bid_cluster.append(bid)

        bid_clusters.append(bid_cluster)

    return bid_clusters


def _validate_constraint_bids(
    all_bids: List[int],
    constraints: List[ConstraintPair],
) -> None:
    known_bids = set(all_bids)

    for left, right in constraints:
        if left not in known_bids:
            raise ConstraintError(f"Unknown variant bid in constraint: {left}")
        if right not in known_bids:
            raise ConstraintError(f"Unknown variant bid in constraint: {right}")


def _validate_no_direct_conflict(
    must_link: List[ConstraintPair],
    cannot_link: List[ConstraintPair],
) -> None:
    normalized_must = {_as_unordered_pair(pair) for pair in must_link}
    normalized_cannot = {_as_unordered_pair(pair) for pair in cannot_link}

    conflicts = normalized_must.intersection(normalized_cannot)

    if conflicts:
        raise ConstraintError(
            f"Contradicting constraints found. "
            f"Same pair is both must-link and cannot-link: {conflicts}"
        )


def _build_must_link_components(
    all_bids: List[int],
    must_link: List[ConstraintPair],
) -> UnionFind:
    union_find = UnionFind(all_bids)

    for left, right in must_link:
        union_find.union(left, right)

    return union_find


def _validate_no_must_link_cannot_link_conflict(
    must_link_components: UnionFind,
    cannot_link: List[ConstraintPair],
) -> None:
    for left, right in cannot_link:
        if must_link_components.find(left) == must_link_components.find(right):
            raise ConstraintError(
                f"Contradicting constraints found. Variants {left} and {right} "
                f"are connected by must-link but also constrained by cannot-link."
            )


def _merge_clusters_by_must_link(
    bid_clusters: List[List[int]],
    group_clusters: List[List[Group]],
    must_link: List[ConstraintPair],
) -> List[List[Group]]:
    if not must_link:
        return group_clusters

    bid_to_cluster_index = {}

    for cluster_index, bid_cluster in enumerate(bid_clusters):
        for bid in bid_cluster:
            bid_to_cluster_index[bid] = cluster_index

    cluster_union_find = UnionFind(list(range(len(group_clusters))))

    for left_bid, right_bid in must_link:
        left_cluster_index = bid_to_cluster_index[left_bid]
        right_cluster_index = bid_to_cluster_index[right_bid]

        cluster_union_find.union(left_cluster_index, right_cluster_index)

    merged_clusters_by_root: Dict[int, List[Group]] = {}

    for cluster_index, group_cluster in enumerate(group_clusters):
        root = cluster_union_find.find(cluster_index)

        if root not in merged_clusters_by_root:
            merged_clusters_by_root[root] = []

        merged_clusters_by_root[root].extend(group_cluster)

    return list(merged_clusters_by_root.values())


def _repair_cannot_link_conflicts(
    clusters: List[List[Group]],
    must_link_components: UnionFind,
    cannot_link: List[ConstraintPair],
) -> List[List[Group]]:
    """
    Repair cannot-link violations by moving a conflicting must-link component
    to the most similar legal cluster.

    If no legal target cluster exists, the component becomes a new singleton
    cluster.
    """

    if not cannot_link:
        return clusters


    repaired_clusters = [list(cluster) for cluster in clusters]

    total_bids = len(_get_all_bids_from_clusters(repaired_clusters))
    max_iterations = max(1, len(cannot_link) * max(1, total_bids) * 2)
    iteration_count = 0

    changed = True

    while changed:
        iteration_count += 1

        if iteration_count > max_iterations:
            raise ConstraintError(
                "Could not repair all cannot-link constraints within the "
                "iteration limit. The constraints may be too complex for the "
                "current post-processing heuristic."
            )

        changed = False

        for source_cluster_index, source_cluster in enumerate(repaired_clusters):
            if not source_cluster:
                continue

            bid_to_group = _get_bid_to_group_mapping(source_cluster)
            source_bids = set(bid_to_group.keys())

            violation = _find_cannot_link_violation(source_bids, cannot_link)

            if violation is None:
                continue

            left_bid, right_bid = violation

            moving_bids = _choose_moving_component(
                left_bid=left_bid,
                right_bid=right_bid,
                cluster_bids=source_bids,
                bid_to_group=bid_to_group,
                must_link_components=must_link_components,
            )

            moving_groups = [bid_to_group[bid] for bid in moving_bids]

            for group in moving_groups:
                source_cluster.remove(group)

            target_cluster_index = _find_best_legal_target_cluster(
                moving_bids=moving_bids,
                moving_groups=moving_groups,
                clusters=repaired_clusters,
                source_cluster_index=source_cluster_index,
                cannot_link=cannot_link,
            )

            if target_cluster_index is None:
                repaired_clusters.append(moving_groups)
            else:
                repaired_clusters[target_cluster_index].extend(moving_groups)

            changed = True
            break

    return [cluster for cluster in repaired_clusters if len(cluster) > 0]


def _get_all_bids_from_clusters(clusters: List[List[Group]]) -> Set[int]:
    all_bids: Set[int] = set()

    for cluster in clusters:
        if not cluster:
            continue

        all_bids.update(_get_bid_to_group_mapping(cluster).keys())

    return all_bids


def _find_cannot_link_violation(
    cluster_bids: Set[int],
    cannot_link: List[ConstraintPair],
) -> Optional[ConstraintPair]:
    for left_bid, right_bid in cannot_link:
        if left_bid in cluster_bids and right_bid in cluster_bids:
            return left_bid, right_bid

    return None


def _choose_moving_component(
    left_bid: int,
    right_bid: int,
    cluster_bids: Set[int],
    bid_to_group: Dict[int, Group],
    must_link_components: UnionFind,
) -> Set[int]:
    """
    Choose which side of a cannot-link conflict should be moved.

    Primary rule:
    - Move the smaller must-link component to minimize changes to the original
      clustering result.

    Tie-break rule:
    - If both components have the same size, move the component that is less
      similar to the remaining variants in the source cluster.
    """

    left_component = _get_component_bids(
        bid=left_bid,
        cluster_bids=cluster_bids,
        must_link_components=must_link_components,
    )

    right_component = _get_component_bids(
        bid=right_bid,
        cluster_bids=cluster_bids,
        must_link_components=must_link_components,
    )

    if len(left_component) < len(right_component):
        return left_component

    if len(right_component) < len(left_component):
        return right_component

    left_similarity = _calculate_component_similarity_to_remaining_cluster(
        component_bids=left_component,
        bid_to_group=bid_to_group,
    )

    right_similarity = _calculate_component_similarity_to_remaining_cluster(
        component_bids=right_component,
        bid_to_group=bid_to_group,
    )

    if left_similarity < right_similarity:
        return left_component

    if right_similarity < left_similarity:
        return right_component

    # Deterministic fallback for fully equal cases.
    # This avoids depending on set iteration order.
    if min(left_component) > min(right_component):
        return left_component

    return right_component


def _calculate_component_similarity_to_remaining_cluster(
    component_bids: Set[int],
    bid_to_group: Dict[int, Group],
) -> float:
    component_groups = [
        group for bid, group in bid_to_group.items() if bid in component_bids
    ]

    remaining_groups = [
        group for bid, group in bid_to_group.items() if bid not in component_bids
    ]

    if not remaining_groups:
        return 0.0

    return _calculate_group_list_similarity(
        left_groups=component_groups,
        right_groups=remaining_groups,
    )


def _get_component_bids(
    bid: int,
    cluster_bids: Set[int],
    must_link_components: UnionFind,
) -> Set[int]:
    component_root = must_link_components.find(bid)

    return {
        other_bid
        for other_bid in cluster_bids
        if must_link_components.find(other_bid) == component_root
    }


def _find_best_legal_target_cluster(
    moving_bids: Set[int],
    moving_groups: List[Group],
    clusters: List[List[Group]],
    source_cluster_index: int,
    cannot_link: List[ConstraintPair],
) -> Optional[int]:
    best_cluster_index = None
    best_similarity = -1.0

    for candidate_cluster_index, candidate_cluster in enumerate(clusters):
        if candidate_cluster_index == source_cluster_index:
            continue

        if not candidate_cluster:
            continue

        candidate_bids = set(_get_bid_to_group_mapping(candidate_cluster).keys())

        if not _is_legal_target_cluster(
            moving_bids=moving_bids,
            target_bids=candidate_bids,
            cannot_link=cannot_link,
        ):
            continue

        similarity = _calculate_group_list_similarity(
            left_groups=moving_groups,
            right_groups=candidate_cluster,
        )

        if similarity > best_similarity:
            best_similarity = similarity
            best_cluster_index = candidate_cluster_index

    return best_cluster_index


def _is_legal_target_cluster(
    moving_bids: Set[int],
    target_bids: Set[int],
    cannot_link: List[ConstraintPair],
) -> bool:
    for left_bid, right_bid in cannot_link:
        if left_bid in moving_bids and right_bid in target_bids:
            return False

        if right_bid in moving_bids and left_bid in target_bids:
            return False

    return True


def _calculate_group_list_similarity(
    left_groups: List[Group],
    right_groups: List[Group],
) -> float:
    """
    Calculate a lightweight similarity score between two groups of variants.

    The score is based on weighted Jaccard similarity over activity-label counts:

    sum(min(count_left(label), count_right(label)))
    /
    sum(max(count_left(label), count_right(label)))

    This is only a local heuristic for reassignment during post-processing.
    """

    left_counts = _extract_activity_label_counts_from_groups(left_groups)
    right_counts = _extract_activity_label_counts_from_groups(right_groups)

    all_labels = set(left_counts.keys()).union(right_counts.keys())

    if not all_labels:
        return 0.0

    intersection_size = sum(
        min(left_counts[label], right_counts[label]) for label in all_labels
    )

    union_size = sum(
        max(left_counts[label], right_counts[label]) for label in all_labels
    )

    if union_size == 0:
        return 0.0

    return intersection_size / union_size


def _extract_activity_label_counts_from_groups(groups: List[Group]) -> Counter:
    label_counts = Counter()

    for group in groups:
        try:
            serialized_group = group.serialize()
            label_counts.update(
                _extract_activity_label_counts_from_serialized(serialized_group)
            )
        except Exception:
            label_counts.update([str(group)])

    return label_counts


def _extract_activity_label_counts_from_serialized(serialized) -> Counter:
    label_counts = Counter()

    if isinstance(serialized, dict):
        if "leaf" in serialized:
            leaf = serialized["leaf"]

            if isinstance(leaf, list):
                label_counts.update(str(label) for label in leaf)
            else:
                label_counts.update([str(leaf)])

        for value in serialized.values():
            label_counts.update(
                _extract_activity_label_counts_from_serialized(value)
            )

    elif isinstance(serialized, list):
        for element in serialized:
            label_counts.update(
                _extract_activity_label_counts_from_serialized(element)
            )

    return label_counts


def _get_bid_to_group_mapping(cluster: List[Group]) -> Dict[int, Group]:
    bid_to_group = {}

    for group in cluster:
        bid, _ = cache_util.map_group_to_cached_variant(group)

        if bid is None:
            raise ConstraintError(
                "Could not map clustered group back to cached variant."
            )

        bid_to_group[bid] = group

    return bid_to_group


def _as_unordered_pair(pair: ConstraintPair) -> Tuple[int, int]:
    left, right = pair
    return tuple(sorted((left, right)))