from ..generator.structures import Node
from .domain import initialize_write_queries


domain = {
    "entities": {
        "Cu": {
            "name": "Customer",
            "card": 32418,
            "attr": {
                "idC": { "card": 32418, "type": "str", "len": 4.66, "pk": True, "fk": False },
                "name": { "card": 32418, "type": "str", "len": 19.27, "pk": False, "fk": False },
                "country": { "card": 50, "type": "str", "len": 8.04, "pk": False, "fk": False },
            }
        },
        "Or": {
            "name": "Order",
            "card": 1113951,
            "attr": {
                "idO": { "card": 1113951, "type": "str", "len": 6, "pk": True, "fk": False },
                "date": { "card": 365, "type": "date", "len": 1, "pk": False, "fk": False },
                "totalPrice": { "card": 1113951, "type": "float", "len": 1, "pk": False, "fk": False },
                "deliveryDate": { "card": 365, "type": "date", "len": 1, "pk": False, "fk": False },
                "idC": { "card": 32418, "type": "int", "len": 1, "pk": True, "fk": True },
                "idR": { "card": 16, "type": "int", "len": 1, "pk": True, "fk": True },
                "idY": { "card": 1113951, "type": "int", "len": 1, "pk": True, "fk": True },
            }
        },
        "It": {
            "name": "Item",
            "card": 1789082,
            "attr": {
                "idI": { "card": 1789082, "type": "str", "len": 6.38, "pk": True, "fk": False },
                "quantity": { "card": 100, "type": "int", "len": 1, "pk": False, "fk": False },
                "idO": { "card": 1113951, "type": "str", "len": 6, "pk": True, "fk": True },
                "idP": { "card": 900, "type": "str", "len": 2.88, "pk": True, "fk": True },
            }
        },
        "Pr": {
            "name": "Product",
            "card": 900,
            "attr": {
                "idP": { "card": 900, "type": "str", "len": 2.88, "pk": True, "fk": False },
                "price": { "card": 200, "type": "float", "len": 1, "pk": False, "fk": False },
                "description": { "card": 900, "type": "str", "len": 12.78, "pk": False, "fk": False },
                "idS": { "card": 165, "type": "str", "len": 2.35, "pk": True, "fk": True },
                "idT": { "card": 61, "type": "str", "len": 1.85, "pk": True, "fk": True },
            }
        },
        "Cr": {
            "name": "Carrier",
            "card": 16,
            "attr": {
                "idR": { "card": 16, "type": "str", "len": 1.44, "pk": True, "fk": False },
                "name": { "card": 16, "type": "str", "len": 18.25, "pk": False, "fk": False },
                "contacts": { "card": 16, "type": "str", "len": 17.69, "pk": False, "fk": False },
            }
        },
        "Py": {
            "name": "Payment",
            "card": 1113951,
            "attr": {
                "idY": { "card": 1113951, "type": "str", "len": 6, "pk": True, "fk": False },
                "paymentDate": { "card": 365, "type": "date", "len": 1, "pk": False, "fk": False },
            }
        },
        "Su": {
            "name": "Supplier",
            "card": 165,
            "attr": {
                "idS": { "card": 165, "type": "str", "len": 2.35, "pk": True, "fk": False },
                "name": { "card": 100, "type": "str", "len": 7.69, "pk": False, "fk": False },
                "contacts": { "card": 165, "type": "str", "len": 19.49, "pk": False, "fk": False },
            }
        },
        "Ct": {
            "name": "Category",
            "card": 61,
            "attr": {
                "idT": { "card": 61, "type": "str", "len": 1.85, "pk": True, "fk": False },
                "description": { "card": 61, "type": "str", "len": 14.30, "pk": False, "fk": False },
                "type": { "card": 15, "type": "str", "len": 10.75, "pk": False, "fk": False },
            }
        },
    },
    "relationships": {
        "requests": { "from": "Cu", "to": "Or", "avgCard": 34.36, "maxCard": 61.0, "fromAtt": "idC", "toAtt": "idC" },
        "consists_of": { "from": "Or", "to": "It", "avgCard": 1.6, "maxCard": 11.0, "fromAtt": "idO", "toAtt": "idO" },
        "commits": { "from": "Py", "to": "Or", "avgCard": 1.0, "maxCard": 1.0, "fromAtt": "idY", "toAtt": "idY" },
        "delivers": { "from": "Cr", "to": "Or", "avgCard": 69621.9, "maxCard": 69978.0, "fromAtt": "idR", "toAtt": "idR" },
        "references": { "from": "Pr", "to": "It", "avgCard": 1987.9, "maxCard": 2132.0, "fromAtt": "idP", "toAtt": "idP" },
        "catalogues": { "from": "Ct", "to": "Pr", "avgCard": 14.8, "maxCard": 23.0, "fromAtt": "idT", "toAtt": "idT" },
        "furnishes": { "from": "Su", "to": "Pr", "avgCard": 5.5, "maxCard": 12.0, "fromAtt": "idS", "toAtt": "idS" },
    }

}


def select_read_queries(queries, read_query_ids):
    """Select distinct 1-based read positions, preserving the requested order."""
    selected = []
    seen = set()
    for position in read_query_ids:
        if type(position) is not int or not 1 <= position <= len(queries):
            raise ValueError(f"Read query ID {position!r} must be an integer between 1 and {len(queries)}")
        if position in seen:
            raise ValueError(f"Duplicate read query ID: {position}")
        seen.add(position)
        selected.append(queries[position - 1])
    return selected


def initialize_query_onlinestore(read_query_ids, domain):
    q1t = Node(1)
    q1t.add_child_to(1, Node(2), ix_rel=1)
    q1t.add_child_to(2, Node(3), ix_rel=4)
    q1t.add_child_to(1, Node(0), ix_rel=0)
    q1t.add_sel_pred_to(1,["Or","idO",1])
    q1 = {"name": "q1", "tree": q1t, "freq": 15, "type": "r"}

    q2t = Node(1)
    q2t.add_child_to(1, Node(5), ix_rel=2)
    q2t.add_child_to(1, Node(0), ix_rel=0)
    q2t.add_sel_pred_to(1,["Or","idO",1])
    q2 = {"name": "q2", "tree": q2t, "freq": 9, "type": "r"}

    q3t = Node(0)
    q3t.add_child_to(0, Node(1), ix_rel=0)
    q3t.add_child_to(1, Node(4), ix_rel=3)
    q3t.add_sel_pred_to(0,["Cu","idC",1])
    q3 = {"name": "q3", "tree": q3t, "freq": 4.5, "type": "r" }

    q4t = Node(0)
    q4t.add_child_to(0, Node(1), ix_rel=0)
    q4t.add_child_to(1, Node(5), ix_rel=2)
    q4t.add_sel_pred_to(0,["Cu","idC",1])
    q4 = {"name": "q4", "tree": q4t, "freq": 3, "type": "r"}

    q5t = Node(3)
    q5t.add_child_to(3, Node(2), ix_rel=4)
    q5t.add_child_to(2, Node(1), ix_rel=1)
    q5t.add_sel_pred_to(3,["Pr","idP",1])
    q5 = {"name": "q5", "tree": q5t, "freq": 1, "type": "r"}

    q6t = Node(6)
    q6t.add_child_to(6, Node(3), ix_rel=6)
    q6t.add_child_to(3, Node(7), ix_rel=5)
    q6t.add_sel_pred_to(6,["Su","idS",1])
    q6 = {"name": "q6", "tree": q6t, "freq": 1, "type": "r"}


    queries = [q1, q2, q3, q4, q5, q6]
    
    return select_read_queries(queries, read_query_ids), initialize_write_queries(domain)
