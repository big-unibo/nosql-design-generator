from .generator.structures import Edge, Node


def entity_short(domain, ix_entity):
    if domain is None:
        return str(ix_entity)
    try:
        return domain["entities"][ix_entity]["short"]
    except Exception:
        return str(ix_entity)


def relationship_name(domain, ix_rel):
    if ix_rel is None:
        return None
    if domain is None:
        return str(ix_rel)
    try:
        relationships = domain["relationships"]
        if isinstance(relationships, dict):
            return list(relationships.keys())[ix_rel]
        return relationships[ix_rel]["name"]
    except Exception:
        return str(ix_rel)


def node_to_payload(root, domain=None):
    nodes = []
    edges = []

    def visit(node):
        node_id = f"n{len(nodes)}"
        nodes.append(
            {
                "id": node_id,
                "entity_ix": node.ix_entity,
                "entity": entity_short(domain, node.ix_entity),
                "sel_pred": make_json_safe(node.sel_pred, domain),
            }
        )

        for edge in node.edges:
            child_id = visit(edge.to)
            edges.append(
                {
                    "from": node_id,
                    "to": child_id,
                    "rel_ix": edge.ix_rel,
                    "rel": relationship_name(domain, edge.ix_rel),
                    "label": edge.properties.get("label")
                    if edge.properties is not None
                    else None,
                }
            )

        return node_id

    root_id = visit(root)
    return {
        "root": root_id,
        "nodes": nodes,
        "edges": edges,
        "text": root.print_with_names(domain) if domain is not None else str(root),
    }


def edge_to_payload(edge, domain=None):
    return {
        "to": node_to_payload(edge.to, domain),
        "rel_ix": edge.ix_rel,
        "rel": relationship_name(domain, edge.ix_rel),
        "properties": make_json_safe(edge.properties, domain),
    }


def make_json_safe(value, domain=None):
    if isinstance(value, Node):
        return node_to_payload(value, domain)
    if isinstance(value, Edge):
        return edge_to_payload(value, domain)
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, tuple):
        return [make_json_safe(item, domain) for item in value]
    if isinstance(value, list):
        return [make_json_safe(item, domain) for item in value]
    if isinstance(value, set):
        return sorted(make_json_safe(item, domain) for item in value)
    if isinstance(value, dict):
        safe = {}
        for key, item in value.items():
            if key == "graph":
                continue
            safe[str(key)] = make_json_safe(item, domain)
        return safe
    return str(value)
