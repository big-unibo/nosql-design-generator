import math
from copy import deepcopy
import networkx as nx

'''
MAIN PAPER FUNCTIONS
'''

def costNumDocs(domain,qp):
    for i in range(len(qp["aps"])):
        root = getRootOfColl(qp["aps"][i]["c"])
        sps = list(qp["aps"][i]["sp"])
        if i>0:
            sps.append(getJoinSp(domain,qp["aps"],i))
        qp["aps"][i]["sps"] = sps # Added to redo filterInst with a rerooted collection at a later stage if needed

        # get indexed attributes
        if "ix" not in qp["aps"][i].keys() or len(qp["aps"][i]["ix"])==0:
            qp["aps"][i]["ix"] = []
            qp["aps"][i]["ix"] = list(dict.fromkeys((att[0], att[1]) for att in sps))
        # A selection and a join can constrain the same indexed attribute.
        # Match each predicate once, irrespective of duplicate index entries.
        qp["aps"][i]["ix"] = list(dict.fromkeys(tuple(att) for att in qp["aps"][i]["ix"]))
        indexed = {tuple(att) for att in qp["aps"][i]["ix"]}
        isps = [sp for sp in sps if (sp[0], sp[1]) in indexed]
        qp["aps"][i]["isps"] = isps # Added to do getJoinSp at a later stage if needed

        #if len([sp for sp in sps if sp[0]==root and sp[1]==getPkOfEntity(domain,root)])>0:
        #if len(sps)==1 and (sps[0][0]==root and sps[0][1]==getPkOfEntity(domain,root)): 
        #    qp["aps"][i]["n_ix"] = 0
        #else:
        maxCardIx = math.prod([getCardOfAttr(domain,sp[0],sp[1]) for sp in isps]) 
        
        qp["aps"][i]["n_ix"] = math.prod([sp[2] for sp in sps]) * min(maxCardIx,maxCardInFilter(domain,sps)) / maxCardIx 
        qp["aps"][i]["n_doc"] = filterInst(domain,qp["aps"][i]["c"],root,isps)
        qp["aps"][i]["n_res"] = filterInst(domain,qp["aps"][i]["c"],root,sps)
    qp["n_ix"] = sum([qp["aps"][i]["n_ix"] for i in range(len(qp["aps"]))])
    qp["n_doc"] = sum([qp["aps"][i]["n_doc"] for i in range(len(qp["aps"]))])
    return


def relInst(domain,n_orig, e_orig, e_dest):
    n_dest = n_orig
    for (r,dir) in find_relationship_path(domain, e_orig, e_dest):
        if dir=="to-many":
            #n_dest = math.ceil(n_dest * domain["relationships"][r]["avgCard"]) # ceil version
            n_dest = (n_dest * domain["relationships"][r]["avgCard"]) # plain avgCard version
            # n_dest = (n_dest * round(domain["relationships"][r]["avgCard"])) # rounded avgCard version
            # n_dest = math.ceil(n_dest * round(domain["relationships"][r]["avgCard"])) # rounded ceil avgCard version
        else:
            e_par = domain["relationships"][r]["from"]
            n_dest = Cardenas(domain,n_dest, e_par)
            
    return n_dest


def getJoinSp(domain,qp,i):
    if i==0:
        return []
    api = qp[i]
    r = domain["relationships"][api["r"]]
    e_join_i = r["from"] if r["from"] in get_entities_in_coll(api["c"]) else r["to"]
    e_join_j = r["to"] if r["from"]==e_join_i else r["from"]

    # Code below breaks if both e_join_i and e_join_j are in api['c'] (not optimal, but still..)
    # In such a case, check the order of entities in the jp
    if e_join_i in get_entities_in_coll(api["c"]) and e_join_j in get_entities_in_coll(api["c"]):
        e_join_i = api['jp'][1][0]
        e_join_j = api['jp'][0][0]

    l_prev = []
    for j in range(min(i,len(qp))):
        if e_join_j in get_entities_in_coll(qp[j]["c"]):
            l_prev.append(j)
    prev = max(l_prev)
    nv = filterInst(domain,reroot(qp[prev]["c"],e_join_j,domain),e_join_j,qp[prev]["isps"]) # prendo la cardinalità dell'entità di e_join_j in funzione dei filtri che sono già stati applicati
    if(e_join_j==r["to"]):
        nv = relInst(domain,nv,e_join_j,e_join_i) # poi propago la cardinalità fino a e_join_i
    ja = getJoinAttr(e_join_i,r)
    return (e_join_i,ja,nv)

def applySps(domain, n_inst, e, sps):
    for sp in sps:
        if sp[0]==e:
            n_inst = n_inst * sp[2]/domain["entities"][e]["attr"][sp[1]]["card"]
    return n_inst

def filterInst(domain,c,e,sps):
    n_inst = domain["entities"][e]["card"]
    if get_children_of_e_in_c(e,c):
        for e_nested in get_children_of_e_in_c(e,c):
            nestedFilterInst = filterInst(domain,c,e_nested,sps)
            if nestedFilterInst<domain["entities"][e_nested]["card"]:
                n_inst = n_inst * relInst(domain,nestedFilterInst,e_nested,e)/domain["entities"][e]["card"]
    # for sp in sps:
    #     if sp[0]==e:
    #         n_inst = n_inst * sp[2]/domain["entities"][e]["attr"][sp[1]]["card"]
    # return n_inst
    return applySps(domain, n_inst, e, sps)


'''
UTILS
'''

def serialize_value(val):
    return val*0.5

def compress_list(val):
    return val*0.5

# Cardenas funtion
def cardenas_function(n1,n2):
    return round(n2*(1-(1-1/n2)**n1),5)

# Call to Cardenas' function according with paper
def Cardenas(domain,n,e):
    card = domain["entities"][e]["card"]
    #return math.ceil(cardenas_function(n,card))
    return cardenas_function(n,card)

# Get max cardinality of an entity in a collection
def maxCard(domain,c):
    maxCard = 0
    for e in get_entities_in_coll(c):
        if e and domain["entities"][e]["card"]>maxCard:
            maxCard = domain["entities"][e]["card"]
    return maxCard

# Get max cardinality of an entity in a filter
def maxCardInFilter(domain,sps):
    maxCard = 0
    for sp in sps:
        e= sp[0]
        if e and domain["entities"][e]["card"]>maxCard:
           maxCard = domain["entities"][e]["card"]
    return maxCard

# Returns the name of the attribute that is the join attribute of a relationship
def getJoinAttr(e,r):
    return r["fromAtt"] if r["from"]==e else r["toAtt"]

# Returns the name of the primary key of an entity
def getPkOfEntity(domain,e):
    for attKey in domain["entities"][e]["attr"]:
        att = domain["entities"][e]["attr"][attKey]
        if att["pk"]:
            return attKey
    return None

# Returns the name of the primary entity of a collection
def getRootOfColl(c):
    if isinstance(c, dict):
        return list(c.keys())[0]
    elif isinstance(c, set):
        return list(c)[0]
    else:
        raise TypeError("Input must be a dictionary or a set")

# Utility function to navigate the tree of relationships
def build_graph(domain):
    G = nx.Graph()  # Change to undirected graph to allow bidirectional navigation
    
    for rel, details in domain["relationships"].items():
        G.add_edge(details["from"], details["to"], label=rel, direction=(details["from"], details["to"]))
    
    return G

# Returns the (unique) path between two entities (start and end)
# It returns tuples in the form (rel, label) where rel is the relationship and label is "to-one" or "to-many"
def find_relationship_path(domain, start, end):
    G = build_graph(domain)
    path = nx.shortest_path(G, source=start, target=end)
    
    relationships = []
    for i in range(len(path) - 1):
        rel = G[path[i]][path[i + 1]]['label']
        correct_direction = (path[i], path[i + 1]) == G[path[i]][path[i + 1]]['direction']
        relationships.append((rel, "to-many" if correct_direction else "to-one"))
    
    return relationships
# Example usage:
# start_entity = "Cu"
# end_entity = "Py"
# print(find_relationship_path(domain, start_entity, end_entity))

# Returns the set of entity names in a collection (recursive function)
def get_entities_in_coll(c, keys_set=None):
    if keys_set is None:
        keys_set = set()
    
    if isinstance(c, set):
        keys_set.update(c)
    elif isinstance(c, dict):
        for key, value in c.items():
            keys_set.add(key)
            if isinstance(value, dict):
                get_entities_in_coll(value, keys_set)
            else:
                if isinstance(value, set):
                    keys_set.update(value)
                else:
                    keys_set.add(value)
    else:
        keys_set.add(c)
    
    returned_key_set = { k for k in keys_set if k is not None }
    return returned_key_set
# Example usage
# c = {"Ct": {"Pr": {"It", "Su"}}}
# all_keys_and_leaves = get_entities_in_coll(c)
# print(all_keys_and_leaves)  # Output: {'Ct', 'Pr', 'It', 'Su'}

# Returns the set of entity names of the DIRECT CHILDREN of e in a collection (recursive function)
def get_children_of_e_in_c(e, c):
    if e in c:
        return set(c[e].keys()) if isinstance(c[e], dict) else c[e]
    for key, value in c.items():
        if isinstance(value, dict):
            result = get_children_of_e_in_c(e, value)
            if result is not None:
                return result
    return None




def derive_tree_from_graph(graph, root, node_list):
    """
    Derives a tree from the given graph with the specified root and nodes.

    Parameters:
        graph (nx.Graph): The input graph.
        root (str): The name of the root node.
        node_list (list): List of node names to include in the tree.

    Returns:
        nx.DiGraph: A directed tree derived from the graph.
    """
    # Create a subgraph with only the specified nodes
    subgraph = graph.subgraph(node_list)
    
    # Initialize an empty directed graph for the tree
    tree = nx.DiGraph()
    
    # Perform BFS from the root node
    for parent, child in nx.bfs_edges(subgraph, root):
        tree.add_edge(parent, child)
    
    return tree

def extract_node_names(tree_signature):
    """
    Extracts all node names from a tree signature.

    Parameters:
        tree_signature (dict): The tree signature in nested dictionary format.

    Returns:
        list: A list of all node names in the tree.
    """
    nodes = []

    def traverse(tree):
        if isinstance(tree, dict):
            for key, value in tree.items():
                nodes.append(key)  # Add the key (node name)
                traverse(value)    # Recursively traverse the value
        elif isinstance(tree, set):
            nodes.extend(tree)  # Add all elements in the set

    traverse(tree_signature)
    return nodes

import networkx as nx

def derive_tree_signature(tree):
    def find_root(tree):
        """
        Finds the root of a directed tree.

        Parameters:
            tree (nx.DiGraph): The input directed tree.

        Returns:
            str: The root node of the tree.
        """
        for node in tree.nodes:
            if tree.in_degree(node) == 0:  # No incoming edges
                return node
        return None  # No root found (e.g., cyclic graph)

    """
    Derives the tree signature from a NetworkX tree.

    Parameters:
        tree (nx.DiGraph or nx.Graph): The input tree.
        root (str): The root node of the tree.

    Returns:
        dict: The tree signature in nested dictionary format.
    """
    def build_signature(node):
        children = list(tree.successors(node))  # Get children of the node
        if not children:
            return {}  # Leaf node, return empty dictionary
        signature = {}
        for child in children:
            signature[child] = build_signature(child)
        return signature

    root = find_root(tree)
    return {root: build_signature(root)}

def reroot(coll,newRoot,domain):
    node_names = extract_node_names(coll)

    if(len(node_names) == 1):
        return coll
    else:
        tree = derive_tree_from_graph(build_graph(domain), newRoot, node_names)
        return derive_tree_signature(tree)
    
def getCardOfAttr(domain, e, a):
    return domain["entities"][e]["attr"][a]["card"]


def attSize(pm, a_key, a_val, n):
    return len(a_key)*pm["str"] + n*a_val["len"]*pm[a_val["type"]]

def getDocSpaceForEntity(domain, pm, c, e, n, indexes, key_prefix="", log=False):
    docSize = 0
    # if(log): 
    #     print(f"getDocSpace {e} {n}")
    for a in domain["entities"][e]["attr"].keys():
        docSize += attSize(pm, key_prefix+a, domain["entities"][e]["attr"][a], 1)
        if(log): 
            printn = 1 if e==getRootOfColl(c[1]) else n
            print(f"{a}\t{printn}\t{len(key_prefix+a)*pm['str']}\t{domain['entities'][e]['attr'][a]['len']*pm[domain['entities'][e]['attr'][a]['type']]}\t1")

    if get_children_of_e_in_c(e, c[1]):
        for e_nested in get_children_of_e_in_c(e, c[1]):
            # if(log): 
            #     print(f"{e_nested} {relInst(domain, 1, e, e_nested)}")
            size = getDocSpaceForEntity(domain, pm, c, e_nested, math.ceil(relInst(domain, 1, e, e_nested)), indexes, domain["entities"][e_nested]["name"], log)
            docSize += size
            # if(log): 
            #     print(f"extend to {math.ceil(relInst(domain, 1, e, e_nested))} instances of {e_nested}: {size}")

    if e==getRootOfColl(c[1]):
        docSize += pm["docOverhead"]
        docSizeMainAttr = docSize
        # Create fields for indexes on nested attributes
        if indexes is not None and c[0] in indexes:
            for na in indexes[c[0]]["nestedAttrs"]:
                a = domain["entities"][na[0]]["attr"][na[1]]
                nr = math.ceil(relInst(domain, 1, e, na[0]))
                docSize += compress_list(attSize(pm, key_prefix+"list"+na[1], a, nr))
                if(log):
                    print(f"{'list' + na[1]}\t1\t{len(key_prefix+'list' + na[1])}\t{(int)((attSize(pm, key_prefix+'list' + na[1], a, nr) - len(key_prefix+'list' + na[1])) / nr)}\t{nr}")
        # docSizeExtraAttr = docSize - docSizeMainAttr
        # if(log): 
        #     print(f"** Doc size {e} is {docSize} ({docSizeMainAttr}+{docSizeExtraAttr}), given {n} it totals to {docSize * n}")    
        # return (docSize * n, docSizeMainAttr * n, docSizeExtraAttr * n, docSize, docSizeMainAttr, docSizeExtraAttr)
        return serialize_value(docSize) * n
    else:
        return docSize * n

def getDocSpace(domain, pm, c, indexes, log=False):
    cr = getRootOfColl(c[1])
    return getSingleDocSpace(domain, pm, c, indexes, log=log) * domain["entities"][cr]["card"]

def getSingleDocSpace(domain, pm, c, indexes, log=False):
    return getDocSpaceForEntity(domain, pm, c, getRootOfColl(c[1]), 1, indexes, log=log)

def getSingleIxSpace(domain, pm, c, ix, log=False):
    if(log): 
        print(f"- Index {ix}", end="")
    ixSpace, ek, ev, sps, prodA, maxE = 0, 0, 0, [], 1, 0
    for na in ix:
        a = domain["entities"][na[0]]["attr"][na[1]]
        # If relational implementation, key length is not considered in ek
        k = "" if len(ix)>1 else na[1]
        ek += attSize(pm, k, a, 1)
        sps.append((na[0], na[1], 1))
        prodA *= a["card"]
        # print(f"- {na}: attSize: {attSize(pm, na[1], a, 1)}, sp: {(na[0], na[1], 1)}, card: {a["card"]}")
    pk = domain["entities"][getRootOfColl(c[1])]["attr"][getPkOfEntity(domain,getRootOfColl(c[1]))]
    ppe = math.ceil(filterInst(domain, c[1], getRootOfColl(c[1]), sps))
    # print(f"ek: {ek}")
    # print(f"pk: {pk}, ppe: {ppe}")
    ev = pk["len"]*pm[pk["type"]] * ppe
    # print(f"ev = {pk["len"]}*{pm[pk["type"]]}*{ppe} = {ev}")
    maxEname = max(get_entities_in_coll(c[1]), key=lambda e: domain["entities"][e]["card"])
    maxE = domain["entities"][maxEname]["card"]
    # print(f"maxE: {maxE}, prodA: {prodA}")
    cardIx = min(prodA, maxE)
    # print(f"cardIx: {cardIx}")
    # print(f"entry: {ek+ev}")
    singleEntrySpace = ek + ev
    ixSpace = singleEntrySpace * cardIx
    # print(f"ixSpace: {ixSpace} ({ixSpace/1000000} MB)")
    if(log): 
        print(f", space = (ek+ev)*card = ({ek}+{ev})*{cardIx} = {ixSpace}")
    return (singleEntrySpace, ixSpace, ppe)

'''
MONETARY COST FUNCTIONS
'''


def monetaryCostApW(pm, queries_scale, ap, freq, docsize, k_dw):
    return queries_scale * freq * max(
        pm["min_qw"], 
        k_dw(ap["n_doc"], docsize)
    )
def monetaryCostApR(pm, queries_scale, ap, freq, entrysize, docsize, k_ir, k_dr):
    return queries_scale * freq * max(
        pm["min_qr"], 
        k_ir(ap["n_ix"], entrysize) + k_dr(ap["n_doc"], docsize)
    )
def monetaryCostColl(colsize, ixsize, k_s):
    return k_s(colsize + ixsize)

def getIxType(domain, pm, ap):
    (_, _, ppe) = getSingleIxSpace(domain, pm, ("name", ap["c"]), ap["ix"])
    return "unique" if ppe==1 else "secondary"

def calculateApCost(domain, pm, queries_scale, indexes, qp, ap, k_ir, k_dr, k_dw):
    (entrysize, _, _) = getSingleIxSpace(domain, pm, ("name", ap["c"]), ap["ix"])
    ap["n_ix"] = 1 if ap["n_ix"] > 1000 else ap["n_ix"]
    docsize = getSingleDocSpace(domain, pm, ("name", ap["c"]), indexes)

    if(qp["type"]=="r"):
        ap["cost"] = monetaryCostApR(pm, queries_scale, ap, qp["freq"], entrysize, docsize, k_ir, k_dr)
    else:
        ap["cost"] = monetaryCostApW(pm, queries_scale, ap, qp["freq"], docsize, k_dw)

    return ap["cost"]


def get_write_replication_factor(cm, ix_entity, domain, distinct_parents=True):
    """Estimate root documents to update for one instance, along the CM path.

    Traverse from the written entity back to the collection root. To-many
    steps multiply by avgCard; to-one steps estimate distinct parent documents
    with the same Cardenas function used by the read cost model.
    """
    def find_path(node):
        if node.ix_entity == ix_entity:
            return []
        for edge in node.edges:
            path = find_path(edge.to)
            if path is not None:
                return [(node, edge)] + path
        return None

    path = find_path(cm)
    if path is None:
        return None

    copies = 1
    for parent, edge in reversed(path):
        relationship = domain['relationships'][edge.ix_rel]
        parent_entity = domain['entities'][parent.ix_entity]
        child_short = domain['entities'][edge.to.ix_entity]['short']
        if relationship['from'] == child_short and relationship['to'] == parent_entity['short']:
            copies *= relationship['avgCard'] if distinct_parents else math.floor(relationship['avgCard'] + .5)
        elif relationship['from'] == parent_entity['short'] and relationship['to'] == child_short:
            if distinct_parents:
                copies = cardenas_function(copies, parent_entity['card'])
        else:
            raise ValueError(f"Relationship {edge.ix_rel} does not connect the collection nodes")
    return copies
