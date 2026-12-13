from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional
from collections import Counter
import copy

@dataclass
class Node:
    ix_entity: int
    edges: List["Edge"] = field(default_factory=list)
    sel_pred: List[any] = field(default_factory=list)
    indexes: List[any] = field(default_factory=list)
    aps: List[dict] = field(default_factory=list)
    entry_point_for: List[dict] = field(default_factory=list)
    expansion_state: dict = None
    formatted: Optional[dict] = None
    storage_cost: Optional[float] = None

    def set_storage_cost(self, cost: float):
        self.storage_cost = cost

    def add_child(self, child: "Node", ix_rel: int, properties: Optional[dict] = None):
        self.edges.append(Edge(to=child, ix_rel=ix_rel, properties=properties))
    
    def add_child_to(self, parent_ix: int, child: "Node", ix_rel: int, properties: Optional[dict] = None) -> bool:
        # If current node is the parent → add child here
        if self.ix_entity == parent_ix:
            self.add_child(child, ix_rel, properties)
            return True

        # Otherwise recurse into children
        for edge in self.edges:
            if edge.to.add_child_to(parent_ix, child, ix_rel, properties):
                return True

        return False
        
    def add_sel_pred(self, sel_pred:List[any]):
        self.sel_pred.append(sel_pred)

    def add_sel_pred_to(self, ix_entity: int, sel_pred: List[any]) -> bool:
        if self.ix_entity == ix_entity:
            self.add_sel_pred(sel_pred)
            return True

        for edge in self.edges:
            if edge.to.add_sel_pred_to(ix_entity, sel_pred):
                return True

        return False
        
    def add_index(self, index:List[any]):
        self.indexes.append(index)

    def reset_indexes(self):
        self.indexes = []

    def has_sel_pred(self) -> bool:
        return len(self.sel_pred) > 0

    def contains(self, ix_entity: int) -> bool:
        if self.ix_entity == ix_entity:
            return True

        for edge in self.edges:
            if edge.to.contains(ix_entity):
                return True
        return False

    def contains_rel(self, ix_rel: int) -> bool:
        if ix_rel in [e.ix_rel for e in self.edges]:
            return True

        for edge in self.edges:
            if edge.to.contains_rel(ix_rel):
                return True
        return False

    def add_property_to_edge(self, ix_rel: int, key: str, value) -> bool:
        for edge in self.edges:
            if edge.ix_rel == ix_rel:
                if edge.properties is None:
                    edge.properties = {}
                edge.properties[key] = value
                return True

            if edge.to.add_property_to_edge(ix_rel, key, value):
                return True
        return False
    
    
    def count_edge_labels(self) -> Counter:
        counts = Counter()

        for edge in self.edges:
            if edge.properties and 'label' in edge.properties:
                counts[edge.properties['label']] += 1

            # merge counts from subtree
            counts.update(edge.to.count_edge_labels())

        return dict(counts)
    
    def has_nest_triple(self, node1: int, ix_rel: int, node2: int) -> bool:
        for e in self.edges:
            label = e.properties.get("label") if e.properties else None

            if label == "NEST":
                a = self.ix_entity
                b = e.to.ix_entity

                if e.ix_rel == ix_rel and (
                    (a == node1 and b == node2) or
                    (a == node2 and b == node1)
                ):
                    return True

            if e.to.has_nest_triple(node1, ix_rel, node2):
                return True

        return False
    
    def has_triple(self, node1: int, ix_rel: int, node2: int) -> bool:
        for e in self.edges:
            a = self.ix_entity
            b = e.to.ix_entity

            if e.ix_rel == ix_rel and (
                (a == node1 and b == node2) or
                (a == node2 and b == node1)
            ):
                return True

            if e.to.has_triple(node1, ix_rel, node2):
                return True

        return False

    def _paths(self,use_names=False,domain=None):
        if use_names and domain is None:
            raise Exception("Cannot print names without giving the domain in input")

        if not self.edges:
            if not use_names:
                return [[str(self.ix_entity)]]
            else:
                return [[domain['entities'][self.ix_entity]['short']]]

        paths = []
        for edge in self.edges:
            child_paths = edge.to._paths(use_names,domain)
            for path in child_paths:
                print_label = f"_{edge.properties['label'][0:1]}" if edge.properties and 'label' in edge.properties else ""
                str_from = self.ix_entity if not use_names else domain['entities'][self.ix_entity]['short']
                str_red = edge.ix_rel if not use_names else domain['relationships'][edge.ix_rel]['name'][0:3]
                paths.append([f"{str_from} -[{str_red}{print_label}]->"] + path)
        return paths

    def __str__(self) -> str:
        paths = self._paths()
        if not paths:
            return ""

        rendered = []
        prev = None

        for path in paths:
            if prev is None:
                rendered.append(" ".join(path))
            else:
                i = 0
                while i < min(len(prev), len(path)) and prev[i] == path[i]:
                    i += 1
                rendered.append(" ".join(path[i:]))
            prev = path

        return "; ".join(rendered)

    def print_with_names(self,domain) -> str:
        paths = self._paths(use_names=True,domain=domain)
        if not paths:
            return ""

        rendered = []
        prev = None

        for path in paths:
            if prev is None:
                rendered.append(" ".join(path))
            else:
                i = 0
                while i < min(len(prev), len(path)) and prev[i] == path[i]:
                    i += 1
                rendered.append(" ".join(path[i:]))
            prev = path

        return "; ".join(rendered)

    def __repr__(self) -> str:
        return self.__str__()
    
    def set_formatted(self, formatted):
        self.formatted = formatted
    
    def to_nested_dict(self,names_map):
        if not self.edges:
            return {names_map[self.ix_entity]: None}

        children = {}

        for edge in self.edges:
            child = edge.to

            if not child.edges:
                children[names_map[child.ix_entity]] = None
            else:
                children.update(child.to_nested_dict(names_map))

        return {names_map[self.ix_entity]: children}
    
    def reroot(self, ix_entity: int) -> Optional["Node"]:
        """
        Return a new root by reversing edges along the path to ix_entity.
        Mutates the existing tree structure.
        Returns None if ix_entity is not found.
        """

        path = []

        def find_path(node: "Node", incoming_edge: Optional["Edge"] = None) -> bool:
            path.append((node, incoming_edge))

            if node.ix_entity == ix_entity:
                return True

            for edge in node.edges:
                if find_path(edge.to, edge):
                    return True

            path.pop()
            return False

        if not find_path(self):
            return None

        if len(path) == 1:
            return self

        for i in range(len(path) - 1, 0, -1):
            child, incoming_edge = path[i]
            parent, _ = path[i - 1]

            parent.edges.remove(incoming_edge)

            child.edges.append(
                Edge(
                    to=parent,
                    ix_rel=incoming_edge.ix_rel,
                    properties=incoming_edge.properties,
                )
            )

        return path[-1][0]

@dataclass
class Edge:
    to: "Node"
    ix_rel: int
    properties: Optional[dict] = None


### ITERATORS

class DFSIterator:
    def __init__(self, root: "Node"):
        self.stack = [(None, None, root)]
        self.current = None
        self._prune_current = False

    def __iter__(self):
        return self

    def __next__(self):
        # Before advancing, auto-expand the previous current node
        if self.current is not None:
            parent, edge, node = self.current

            if not self._prune_current:
                for e in reversed(node.edges):
                    self.stack.append((node, e, e.to))

        # Reset prune flag for the next current node
        self._prune_current = False

        if not self.stack:
            self.current = None
            return False

        self.current = self.stack.pop()
        return True

    def get_current(self):
        return self.current

    def prune_current(self):
        self._prune_current = True
    
# it = DFSIterator(q3['tree'])

# while next(it):
#     parent, edge, node = it.get_current()
#     print(
#         parent.ix_entity if parent else None,
#         edge.ix_rel if edge else None,
#         node.ix_entity
#     )
#     if node.ix_entity == 0:
#         it.prune_current()
#         print("pruning")

class NFSIterator:
    def __init__(self, root: "Node"):
        self.nest_stack = [(None, None, root)]
        self.ref_stack = []
        self.current = None
        self._prune_current = False

    def __iter__(self):
        return self

    def __next__(self):
        # Expand previously returned node before moving on
        if self.current is not None:
            parent, edge, node = self.current

            if not self._prune_current:
                nest_edges = []
                ref_edges = []

                for e in node.edges:
                    label = None
                    if e.properties is not None:
                        label = e.properties.get("label")

                    if label == "NEST":
                        nest_edges.append(e)
                    elif label == "REF":
                        ref_edges.append(e)
                    else:
                        # optional: choose a default policy
                        # here I treat unlabeled edges like REF
                        ref_edges.append(e)

                # DFS order for NEST:
                # push in reverse so the leftmost child is visited first
                for e in reversed(nest_edges):
                    self.nest_stack.append((node, e, e.to))

                # REF postponed, but still deterministic
                for e in reversed(ref_edges):
                    self.ref_stack.append((node, e, e.to))

        self._prune_current = False

        if self.nest_stack:
            self.current = self.nest_stack.pop()
            return True

        if self.ref_stack:
            self.current = self.ref_stack.pop()
            return True

        self.current = None
        return False

    def get_current(self):
        return self.current

    def prune_current(self):
        self._prune_current = True

    def peek_next_label(self) -> Optional[str]:
        if self.nest_stack:
            _, edge, _ = self.nest_stack[-1]
            return edge.properties.get("label") if edge and edge.properties else None

        if self.ref_stack:
            _, edge, _ = self.ref_stack[-1]
            return edge.properties.get("label") if edge and edge.properties else None

        return None
    
    def next_is_root_or_nest(self) -> bool:
        if self.current is not None and not self._prune_current:
            _, _, node = self.current

            has_nest = any(e.properties.get("label") == "NEST" for e in node.edges)
            has_ref = any(e.properties.get("label") == "REF" for e in node.edges)

            if has_nest:
                return True
            if self.nest_stack:
                return True
            if has_ref:
                return False

        if self.nest_stack:
            return True
        if self.ref_stack:
            return False
        return False
    
# qt=Node(1)
# qt.add_child_to(1,Node(2),0)
# qt.add_child_to(1,Node(3),1)
# qt.add_child_to(2,Node(4),2)
# qt.add_child_to(2,Node(5),3)
# qt.add_child_to(3,Node(6),4)
# qt.add_child_to(3,Node(7),5)
# it = DFSIterator(qt)
# aqt = generate_annotated_query_trees(qt,it)
# print(len(aqt))

# ix = 33
# # it = NFSIterator(query_combos[0][0]['tree'])
# it = NFSIterator(aqt[ix])
# print(aqt[ix], it.next_is_root_or_nest())

# while next(it):
#     parent, edge, node = it.get_current()
#     print(
#         parent.ix_entity if parent else None,
#         f"{edge.ix_rel} ({edge.properties['label']})" if edge else None,
#         node.ix_entity,
#         it.next_is_root_or_nest()
#     )



# TESTING REROOTING
# q1_cu = Node(0)
# q1_cu.add_sel_pred(["Cu","idC",1])
# q1_or = Node(1)
# q1_it = Node(2)
# q1_cu.add_child(q1_or, ix_rel=0)
# q1_or.add_child(q1_it, ix_rel=1)

# q1_new = q1_cu.reroot(1)
# print(q1_new)

@dataclass
class QueryExpansionState:
    visited_cms: List[int] = field(default_factory=list)
    next_cm_to_visit: Optional[int] = None
    visited_entities: List[int] = field(default_factory=list)
    visited_rels: List[int] = field(default_factory=list)
    state: str = 'TODO'
    iterator: Optional[Any] = None
    current_cm_ix: Optional[int] = None
    current_cm_state: int = 0
    join_rel: Optional[Any] = None


@dataclass
class QueryAccessPlan:
    cm: int
    join_rel: Optional[int] = None
    sel_pred: List[Any] = field(default_factory=list)
    jp: Optional[List[Any]] = None
    c: Optional[Any] = None
    ix: List[Any] = field(default_factory=list)
    r: Optional[str] = None
    sp: List[Any] = field(default_factory=list)
    cost: Optional[float] = None


@dataclass
class QueryComboEntry:
    name: str
    tree: Node
    freq: float
    type: str


@dataclass
class Solution:
    id: int
    cms: List[Node] = field(default_factory=list)
    expansion_state: Dict[str, QueryExpansionState] = field(default_factory=dict)
    qps: Dict[str, List[QueryAccessPlan]] = field(default_factory=dict)
    query_combo: Dict[str, QueryComboEntry] = field(default_factory=dict)
    costs: Dict[str, float] = field(default_factory=dict)
    error: Optional[str] = None

    def get_cm_rooted_in_ix_entity(self, ix_entity: int) -> Optional[Node]:
        for cm in self.cms:
            if cm.ix_entity == ix_entity:
                return cm
        return None

    def get_cms_with_ix_entity(self, ix_entity: int) -> List[Node]:
        cms_to_return = []
        for cm in self.cms:
            if cm.ix_entity == ix_entity:
                cms_to_return.append(cm)
        return cms_to_return