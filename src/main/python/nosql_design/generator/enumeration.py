import copy
from copy import deepcopy
from datetime import datetime
from itertools import combinations, product
import math
import pickle
import time

import networkx as nx

from ..costs.evaluate import evaluate_solution
from ..costs.models import CostModel, normalize_cost_model
from .structures import DFSIterator, NFSIterator, Node


### LOG

log_file = 'log.txt'

def log(LOG,msg):
    if LOG:
        with open(log_file, "a") as f:
            f.write(f"{msg}\n")
        # print(msg)

### DOMAIN




def initialize_allowed_redundancies(queries,domain):
    entities = { k:0 for k in range(len(domain['entities'])) } # Define map of entity redundancies, initialized to 0
    for query in queries:
        if query['type'] != 'r':
            continue # Writes are propagated only when evaluating a design.
        it = DFSIterator(query['tree'])
        while next(it):
            node_from, rel, node = it.get_current()
            entities[node.ix_entity] += 1 # Add 1 redundancy allowed for every time an entity is needed in a query
    domain['allowed_redundancies'] = entities

def get_domain_as_graph(domain):
    g = nx.Graph()
    for ix, e in enumerate(domain['entities']):
        g.add_node(ix)
        # print(f'Node {ix}')
    for ix, r in enumerate(domain['relationships']):
        ix_from = [i for i, e in enumerate(domain['entities']) if e['short']==r['from']][0]
        ix_to = [i for i, e in enumerate(domain['entities']) if e['short']==r['to']][0]
        g.add_edge(ix_from,ix_to,edge_id=ix)
        # print(f'Edge {ix} from {ix_from} to {ix_to}')
    domain['graph'] = g

def getDomainPathsFromQueryEntryPointToCollPrimary(ix_primary_entity, ix_entry_point, domain):
    return list(nx.all_simple_paths(domain['graph'], source=ix_entry_point, target=ix_primary_entity)) #FIXME this returns only the list of nodes, not the edges (i.e., no cycles between same couple of entities)

### QUERY ANNOTATION AND COMBINATION

def generate_annotated_query_trees(qt,it,N_BLACKS=False,rerooted=False):
    new_qts = [qt]
    if next(it):
        parent, rel, node = it.get_current()
        if rel is not None:
            new_qts = []
            for label in ['NEST','REF']:
                new_qt = copy.deepcopy(qt)
                new_qt.add_property_to_edge(rel.ix_rel, 'label', label)
                new_it = copy.deepcopy(it)
                new_qts.extend(generate_annotated_query_trees(new_qt,new_it,N_BLACKS=N_BLACKS,rerooted=rerooted))
                if N_BLACKS and label=='REF' and not rerooted:
                    rerooted_qt = copy.deepcopy(new_qt).reroot(node.ix_entity)
                    rerooted_it = copy.deepcopy(it)
                    new_qts.extend(generate_annotated_query_trees(rerooted_qt,rerooted_it,N_BLACKS=N_BLACKS,rerooted=True))
        else:
            new_qts = generate_annotated_query_trees(qt,it,N_BLACKS=N_BLACKS,rerooted=rerooted)
    else:
        new_qts = [qt]
    
    return new_qts

# q = copy.deepcopy(q1['tree'])
# it = DFSIterator(q)
# for qt in generate_annotated_query_trees(q,it):
#     print(f"{qt} -- {qt.count_edge_labels()}")

def annotate_queries(queries, N_BLACKS=False):
    for query in queries:
        if query['type'] != 'r':
            continue
        qt = copy.deepcopy(query['tree'])
        it = DFSIterator(qt)
        aqt = generate_annotated_query_trees(qt,it,N_BLACKS)
        query['annotated_trees'] = aqt

### COLLECTION MODELS

def generate_single_entity_cms(domain):
    """
    Generate all single-entity CMs as objects with metadata.
    """
    return [Node(ix_entity=i) for i in range(len(domain['entities']))]

def generate_combinations_of_single_entity_cms(domain):
    """
    Generate all non-empty combinations of single-entity CMs.
    Each combination is a list of CM objects.
    """
    single_cms = generate_single_entity_cms(domain)

    all_combos = []
    for r in range(1, len(single_cms) + 1):
        for combo in combinations(single_cms, r):
            copied_combo = [copy.deepcopy(cm) for cm in combo]
            all_combos.append({ "cms": copied_combo })

    return all_combos

def get_cm_ix_entry_points_for_query_tree_on_root_set(root_set, query_tree, BEST, LOG):
    '''
    Revised version of assign_queries_to_root_sets
    '''

    log(LOG,f"Processing root set {root_set} with query tree {query_tree}")

    candidate_entry_points = {
        'best': None,
        'runnerup': {},  # Root entity index -> collection position.
        'worst': []
    }

    for i in range(len(root_set['cms'])):
        log(LOG,f"  Processing cm: {root_set['cms'][i]}")
        match_found = False

    
        # ORIGINAL VERSION WHERE THERE IS A DISTINCTION BETWEEN "BEST", "RUNNERUP", AND "WORST"
        if BEST:
            it = DFSIterator(query_tree)
            while next(it):
                node_from, rel, node = it.get_current()

                runnerup_pos = candidate_entry_points['runnerup'].get(node.ix_entity)
                if runnerup_pos is not None:
                    it.prune_current()
                    log(LOG,f"    There is already a runnerup CM: {root_set['cms'][runnerup_pos]}")
                    continue

                if node.ix_entity == root_set['cms'][i].ix_entity:
                    if node.ix_entity == query_tree.ix_entity: # = what was previously query['ix_primary_entity'] (
                        # log(LOG,f"    Query {query['name']} with entry point {query['ix_primary_entity']} is assigned to CM {root_set['cms'][i].ix_entity} -- best match")
                        candidate_entry_points['best'] = i
                        match_found = True
                        break
                    else:
                        # log(LOG,f"    Query {query['name']} with entry point {query['ix_primary_entity']} is assigned to CM {root_set['cms'][i].ix_entity} -- runner up")
                        candidate_entry_points['runnerup'][node.ix_entity] = i
                        match_found = True
                    it.prune_current()
            
            if not match_found:
                # log(LOG,f"    Query {query['name']} with entry point {query['ix_primary_entity']} is assigned to CM {root_set['cms'][i].ix_entity} -- worst case")
                candidate_entry_points['worst'].append(i)

        # HERE WE JUST CONSIDER ALL OF THEM (CLASSIFYING THEM AS WORST)
        else:
            candidate_entry_points['worst'].append(i)

    if candidate_entry_points['best'] is not None: # query['ix_primary_entity']
        return [candidate_entry_points['best']]
    elif candidate_entry_points['runnerup']:
        return list(candidate_entry_points['runnerup'].values())
    else: # query['ix_primary_entity']
        return candidate_entry_points['worst']


### SOLUTIONS

def get_solution_allowed_redundancies_left(cms,domain):
    allowed_redundancies = copy.deepcopy(domain['allowed_redundancies'])
    for cm in cms:
        # print(cm)
        it = DFSIterator(cm)
        while next(it):
            node_from, rel, node = it.get_current()
            allowed_redundancies[node.ix_entity] -= 1 # Remove 1 redundancy for every entity already modeled in a cm
            if allowed_redundancies[node.ix_entity]<0:
                raise Exception(f"!! Too many redundancies for ix_entity {node.ix_entity} in cms {cms}")
    return allowed_redundancies

def check_solution_compliance_with_allowed_redundancies(cms,domain):
    try: 
        get_solution_allowed_redundancies_left(cms,domain)
    except:
        return False
    return True
    
def can_add_entity(ix_entity, cms, domain):
    try:
        allowed_redundancies = get_solution_allowed_redundancies_left(cms,domain)
        return allowed_redundancies[ix_entity]>0
    except:
        return False
    
### OPERATIONS

def mergePathOntoColl(new_cm,path,domain):
    prev_node = None
    for ix_node in path:
        if prev_node is not None and not new_cm.contains(ix_node):
            ix_edge = domain['graph'][prev_node][ix_node]['edge_id']
            new_cm.add_child_to(prev_node, Node(ix_node), ix_edge)
        prev_node = ix_node
    return new_cm

## DEPRECTAED
def link_query_to_cm(entry_point,cm,query_tree,domain):
    '''
    Data una cm ed una query, l'entry point della query sulla cm deve esistere nella cm (va creata in caso contrario) e, con essa, tutte le entity nel path tra l'entry point e le entity della cm
    '''
    new_cms = []
    paths = getDomainPathsFromQueryEntryPointToCollPrimary(entry_point, cm.ix_entity, domain)
    for path in paths:
        # if check_all_edges_are_nested_in_annotated_tree(path,query_tree,domain):
        new_cms.append(mergePathOntoColl(copy.deepcopy(cm),path,domain))
    return new_cms

def is_entity_or_rel_visited(rel, to_node, expansion_state):
    return to_node.ix_entity in expansion_state['visited_entities'] and (rel is None or rel.ix_rel in expansion_state['visited_rels'])

def query_plan_must_be_expanded(query, expansion_state):
    it = NFSIterator(query['tree'])
    while next(it):
        node_from, rel, node = it.get_current()
        if not is_entity_or_rel_visited(rel, node, expansion_state):
            return True
    return False

def get_query_to_navigate(solution):
    todo_list = []
    for query in solution['expansion_state']:
        if solution['expansion_state'][query]['state'] in ['DOING','STARTING']:
            return query, solution['expansion_state'][query]['state']
        elif solution['expansion_state'][query]['state']=='TODO':
            todo_list.append(query)
    if len(todo_list)==0:
        return None, None
    
    query = todo_list[0]
    solution['expansion_state'][query]['state'] = 'STARTING'
    
    return query, solution['expansion_state'][query]['state']

## Check if all queries are fully exploded
def is_complete_solution(solution):
    for query in solution['query_combo']:
        if solution['query_combo'][query]['type'] != 'r':
            continue
        if query_plan_must_be_expanded(solution['query_combo'][query], solution['expansion_state'][query]):
            return False
    return True

## Check if all CMs are used by some query
def is_covering_solution(solution):
    for cm in solution['cms']:
        is_used = False
        for q in solution['qps']:
            for ap in solution['qps'][q]:
                if cm.ix_entity == solution['cms'][ap['cm']].ix_entity:
                    is_used = True
        if not is_used:
            return False
    return True

def generate_new_solution(new_cm, ix_cm, iterator, solution, query_name): 
    new_solution = copy.deepcopy(solution)
    new_iterator = copy.deepcopy(iterator)
    new_solution['cms'][ix_cm] = new_cm
    new_solution['expansion_state'][query_name]['iterator'] = new_iterator
    return new_solution

def check_query_compatibility(solution, query):
    counts = query['tree'].count_edge_labels()
    if counts.get('REF',0)+1 > len(solution['cms']):
        # Not enough CMs to satisfy all joins
        # print(f"NOT ENOUGH JOINS - Excluding solution {solution} with combo {query_combo}")
        return False

    # Anything else?

    return True

def exclude_cms_rooted_in_entity(LOG,ix_entity, solution, expansion_state):
    for cm_ix, cm in enumerate(solution['cms']):
        if cm.ix_entity==ix_entity and cm_ix not in expansion_state['visited_cms']:
            expansion_state['visited_cms'].append(cm_ix)
            log(LOG,f'      Excluding CM {cm} from possible future visitations')


def main_generation(
    solutions_to_expand,
    queries,
    domain,
    LOG=False,
    PRINT_TIME=True,
    INTERVAL=5,
    BEST_ASSIGNMENT=True,
    TRACK_EXCLUDED=False,
    SAVE_TO=None,
    SAVE_FILE=None,
    PRUNING_COST_BASED=False,
    FORGET_SOLUTIONS=False,
    domain_old=None,
    pm=None,
    SAVE_BATCH_SIZE=1000,
    result_saver=None,
    cost_model='cosmosdb',
    queries_scale=1,
    heartbeat=None,
):

    if not isinstance(cost_model, CostModel):
        cost_model = normalize_cost_model(cost_model)
    if isinstance(SAVE_TO, bool):
        SAVE_TO = "FILE" if SAVE_TO else None
    if isinstance(SAVE_TO, str):
        SAVE_TO = SAVE_TO.upper()
    if SAVE_TO not in [None, "FILE", "DB"]:
        raise ValueError("SAVE_TO must be None, 'FILE', or 'DB'")
    if SAVE_TO == "DB" and result_saver is None:
        raise ValueError("SAVE_TO='DB' requires a result_saver")

    read_queries = [query for query in queries if query['type'] == 'r']
    if queries and not read_queries:
        # A write-only workload starts from an empty read design. Costing will
        # supply one root collection for each otherwise unrepresented entity.
        solutions_to_expand = [{'cms': []}]

    min_cost = math.inf
    best_solution = None
    n_processed_states = n_cost_evaluations = max_pending_states = 0
    persistence_seconds = 0.0
    best_found_generation_seconds = None

    def save_solution(solution):
        nonlocal persistence_seconds
        started = time.perf_counter()
        result_saver.add_solution(solution)
        persistence_seconds += time.perf_counter() - started

    tracking_percentage = dict()

    n_added1, n_added2, n_forks_trees, n_max_redundancies1, n_max_redundancies2, n_cannot_add_entity, n_abort_nonsense_join, n_incomplete, n_not_covering, n_no_more_cms, n_pruned_compatibility, n_pruned_costs, n_final = 0,0,0,0,0,0,0,0,0,0,0,0,0

    final_solutions = []
    excluded_solutions = []
    if SAVE_TO == "FILE":
        with open(SAVE_FILE, "wb") as f:
            pass

    current_id = 0
    for sol in solutions_to_expand:
        sol['id'] = current_id
        current_id += 1
        tracking_percentage[sol['id']] = 0

        sol['expansion_state'] = dict()
        sol['qps'] = dict()
        sol['query_combo'] = dict()
        for query in read_queries:
            sol['expansion_state'][query['name']] = { 'visited_cms': [], 'next_cm_to_visit': None, 'visited_entities': [], 'visited_rels': [], 
                                            'state': 'TODO', 'iterator': None,
                                            'current_cm_ix': None, 'current_cm_state': 0 } #, 'join_rel': None
            sol['qps'][query['name']] = []

        # print(sol['id'],sol['cms'],sol['query_combo'])
        

    initial = len(solutions_to_expand)

    start = time.time()
    generation_started = time.perf_counter()
    while len(solutions_to_expand)>0:
        if heartbeat is not None:
            heartbeat()
        max_pending_states = max(max_pending_states, len(solutions_to_expand))
        n_processed_states += 1

        # clear_output(wait=True)
        # print(f"Solutions to process: {len(solutions_to_expand)}")

        if PRINT_TIME:
            diff = time.time() - start
            if diff > INTERVAL:
                n_forks = n_added1+n_added2+n_forks_trees
                n_aborts = n_abort_nonsense_join + n_cannot_add_entity + n_max_redundancies1 + n_max_redundancies2 + n_no_more_cms + n_incomplete + n_not_covering + n_pruned_compatibility + n_pruned_costs
                readable = datetime.fromtimestamp(time.time())
                readable_str = readable.strftime("%Y-%m-%d %H:%M:%S")
                # print(f"[{readable.strftime("%Y-%m-%d %H:%M:%S")}] After {round(diff)} I have {len(solutions_to_expand)} in the pipe, with {n_forks} forks and {n_aborts} aborts ({round(1-(len(solutions_to_expand))/(initial+n_forks),2)})")
                print(f"[{readable_str}] After {round(diff)} I have {len(solutions_to_expand)} in the pipe, with {n_forks} forks and {n_aborts} aborts ({(max(0,sum(tracking_percentage.values())-1)*100/len(tracking_percentage)):.2f}%)")
                start = time.time()

        new_solutions = []
        solution = solutions_to_expand.pop(0)
        log(LOG,f"Working on solution {solution['id']} with CMS {solution['cms']}")

        if solution['id'] in tracking_percentage:
            tracking_percentage[solution['id']] = 1

        # if solution['id']==162:
        #     print(f'Debugging solution {solution['id']} with cms {solution['cms']}')

        query_name, query_state = get_query_to_navigate(solution)
        if query_name is None:
            if not is_complete_solution(solution):
                n_incomplete += 1
                log(LOG,f'  Solution is incomplete (queries are not fully executable) -> ABORT')
            elif not is_covering_solution(solution):
                n_not_covering += 1
                log(LOG,f'  Solution is not covering (there are CMs or parts of CMs that are not accessed by any query) -> ABORT')
            else:
                # Done with the queries
                n_final += 1
                log(LOG,f'  No more queries to navigate -> DONE')
                if PRUNING_COST_BASED:
                    n_cost_evaluations += 1
                    solution = evaluate_solution(solution, domain, domain_old, queries, pm, cost_model=cost_model, queries_scale=queries_scale)
                    if SAVE_TO == "DB":
                        save_solution(solution)
                    if solution['costs']['total_cost'] < min_cost:
                        min_cost = solution['costs']['total_cost']
                        best_solution = solution
                        best_found_generation_seconds = time.perf_counter() - generation_started - persistence_seconds
                        log(LOG,f'  ** New best solution with cost {min_cost:.4f} **')
                    continue

                if SAVE_TO == "FILE":
                    with open(SAVE_FILE, "ab") as f:
                        pickle.dump(solution, f)
                elif SAVE_TO == "DB":
                    n_cost_evaluations += 1
                    solution = evaluate_solution(solution, domain, domain_old, queries, pm, cost_model=cost_model, queries_scale=queries_scale)
                    if solution['costs']['total_cost'] < min_cost:
                        min_cost = solution['costs']['total_cost']
                        best_found_generation_seconds = time.perf_counter() - generation_started - persistence_seconds
                    save_solution(solution)
                    if not FORGET_SOLUTIONS:
                        final_solutions.append(solution)
                elif not FORGET_SOLUTIONS:
                    final_solutions.append(solution)
            continue

        if query_state=='STARTING':

            log(LOG,f'  Query {query_name} is starting; we explode the current solution for all the possible query plans of that query, and we put all the new solutions in the pool')
            query = [q for q in queries if q['name']==query_name][0]
            for query_tree in query['annotated_trees']:
                new_solution = copy.deepcopy(solution)
                query_ann = copy.deepcopy(query)
                del query_ann['annotated_trees']
                query_ann['tree'] = query_tree
                new_solution['query_combo'][query_name] = query_ann
                if check_query_compatibility(new_solution, new_solution['query_combo'][query_name]):
                    new_solution['expansion_state'][query_name]['state'] = 'DOING'

                    entry_points = get_cm_ix_entry_points_for_query_tree_on_root_set(new_solution, query_tree, BEST_ASSIGNMENT, LOG)
                    for cm_ix in entry_points:
                        new_solution_with_entry_point = copy.deepcopy(new_solution)
                        new_solution_with_entry_point['cms'][cm_ix].entry_point_for.append(query_name)
                        new_solution_with_entry_point['expansion_state'][query_name]['next_cm_to_visit'] = cm_ix
                        new_solutions.append(new_solution_with_entry_point)                
            
            if len(new_solutions)==0:
                n_pruned_compatibility += 1
                log(LOG,f'  No compatible query plan for query {query_name} -> ABORT')
            else:  
                # print(f"Generated {len(new_solutions)}/{len(query['annotated_trees'])} new solutions for query {query_name} starting expansion on solution {solution['id']}")
                log(LOG,f"Generated {len(new_solutions)}/{len(query['annotated_trees'])} new solutions for query {query_name} starting expansion on solution {solution['id']}")
                n_forks_trees += len(new_solutions)-1

        else:
            query = solution['query_combo'][query_name]
            
            if not query_plan_must_be_expanded(query, solution['expansion_state'][query_name]):
                log(LOG,f'  Query {query} is finished; putting the solution back in the pool')
                solution['expansion_state'][query_name]['state'] = 'DONE'
                new_solutions = [solution]
            else:    
                log(LOG,f'  Query {query} must be expanded')

                ix_cm = solution['expansion_state'][query_name]['next_cm_to_visit']
                cm = solution['cms'][ix_cm]

                match solution['expansion_state'][query_name]['current_cm_state']:
                    case 0:
                        log(LOG,f'    Aligning CM {cm}')
                        # BEWARE Alignment now works only if there is a nesting relationship all along the path

                        # query_entry_point = query['ix_primary_entity'] if len(solution['expansion_state'][query_name]['visited_cms'])==0 else solution['expansion_state'][query_name]['join_rel'].to.ix_entity
                        query_entry_point = query['tree'].ix_entity if len(solution['expansion_state'][query_name]['visited_cms'])==0 else solution['expansion_state'][query_name]['join_rel'].to.ix_entity

                        # cm.solution['expansion_state'] = copy.deepcopy(solution['expansion_state'])
                        log(LOG,f'      The entry point of the query is on entity {query_entry_point}; checking linkage')
                        
                        new_cms = link_query_to_cm(query_entry_point,cm,solution['query_combo'][query_name]['tree'],domain)
                        # if not check_solution_compliance_with_allowed_redundancies(new_cms,domain):
                        #     n_max_redundancies1 += 1
                        #     log(LOG,'      !! Error, query cannot be resolved: max redundancy exceeded')
                        #     continue

                        if len(new_cms)==0:
                            # The query cannot be resolved, so it will not be saved
                            n_cannot_add_entity += 1
                            log(LOG,'      !! Error, query cannot be resolved: there is no way to add the query entry point to the cm')
                            continue

                        solution['expansion_state'][query_name]['current_cm_state'] = 1
                        solution['expansion_state'][query_name]['visited_cms'].append(ix_cm)

                        jp  = None 
                        if 'join_rel' in solution['expansion_state'][query_name]:
                            rel = domain['relationships'][solution['expansion_state'][query_name]['join_rel'].ix_rel]
                            if get_short_name_of_entity(domain, query_entry_point) == rel['to']: # sono al dritto
                                jp = [ [rel['from'], rel['fromAtt']], [rel['to'], rel['toAtt']] ]
                            else: # sono al rovescio
                                jp = [ [rel['to'], rel['toAtt']], [rel['from'], rel['fromAtt']] ]
                            
                        solution['qps'][query['name']].append({ 'cm': ix_cm, 'join_rel': None if 'join_rel' not in solution['expansion_state'][query_name] else solution['expansion_state'][query_name]['join_rel'].ix_rel, 'sel_pred': [], 'jp': jp })

                        new_iterator = NFSIterator(query['tree'])       
                        # Align iterator to entry_point
                        while next(new_iterator):
                            _, _, node = new_iterator.get_current()
                            if node.ix_entity==query_entry_point:
                                break
                        solution['expansion_state'][query_name]['visited_entities'].append(node.ix_entity)
                        log(LOG,f'      Marking entity {node.ix_entity} as visited')
                        if node.has_sel_pred():
                            solution['qps'][query['name']][-1]['sel_pred'].extend(node.sel_pred)
                        new_solutions_tmp = [generate_new_solution(new_cm, ix_cm, new_iterator, solution, query_name) for new_cm in new_cms]
                        new_solutions = [new_solution for new_solution in new_solutions_tmp if check_solution_compliance_with_allowed_redundancies(new_solution['cms'],domain)]

                        if TRACK_EXCLUDED:
                            new_exc_solutions = [new_solution for new_solution in new_solutions_tmp if not check_solution_compliance_with_allowed_redundancies(new_solution['cms'],domain)]
                            for sol in new_exc_solutions:
                                sol['error'] = f"align {query['name']} {query['tree']} on cm {cm}"
                            # excluded_solutions = excluded_solutions + new_exc_solutions

                        n_added_here = max(0,len(new_solutions)-1)
                        n_max_redundancies_here = max(0,len(new_solutions_tmp)-len(new_solutions))
                        
                        n_added1 += n_added_here
                        n_max_redundancies1 += n_max_redundancies_here
                        str_max_red = "" if n_max_redundancies_here==0 else f" (with {n_max_redundancies_here} discarded for exceeded redundancies)"

                        log(LOG,f'      Linkage returned {len(new_cms)} solutions{str_max_red}: {new_cms}')

                    case 1:
                        log(LOG,f'    Expanding CM {cm}')

                        expansion_successful = True
                        expansion_state = solution['expansion_state'][query_name]

                        it = expansion_state['iterator']
                        while it.next_is_root_or_nest() and next(it):
                            parent, rel, node = it.get_current()
                            label = "_"+rel.properties.get("label")[0:1] if rel and rel.properties else None

                            if parent:
                                log(LOG,f'      Iterator on {parent.ix_entity}-{rel.ix_rel}{label}-{node.ix_entity}')
                            else:
                                log(LOG,f'      Iterator on {node.ix_entity}')

                            if is_entity_or_rel_visited(rel, node, expansion_state):
                                log(LOG,f'      Already visited --> skipping')
                                continue

                            if label is not None and label=='REF':
                                raise Exception('Why are we here?')
                                break
                            
                            else: # no label or 'NEST'

                                if cm.contains(node.ix_entity):
                                    expansion_state['visited_entities'].append(node.ix_entity)
                                    if node.has_sel_pred():
                                        solution['qps'][query['name']][-1]['sel_pred'].extend(node.sel_pred)
                                    if rel is not None and cm.contains_rel(rel.ix_rel):
                                        expansion_state['visited_rels'].append(rel.ix_rel)
                                        log(LOG,f'      CM already has rel {rel.ix_rel} and entity {node.ix_entity} --> marking them as visited')
                                    else:
                                        log(LOG,f'      CM already has entity {node.ix_entity} --> marking it as visited')
                                    exclude_cms_rooted_in_entity(LOG,node.ix_entity,solution,expansion_state)
                                    continue
                                elif parent is not None and cm.contains(parent.ix_entity):
                                    # extend
                                    if can_add_entity(node.ix_entity, solution['cms'], domain):
                                        expansion_state['visited_entities'].append(node.ix_entity)
                                        if node.has_sel_pred():
                                            solution['qps'][query['name']][-1]['sel_pred'].extend(node.sel_pred)
                                        if rel is not None:
                                            cm.add_child_to(parent.ix_entity, Node(node.ix_entity), rel.ix_rel)
                                            expansion_state['visited_rels'].append(rel.ix_rel)
                                            log(LOG,f'      CM does not have rel {rel.ix_rel} and entity {node.ix_entity} but has parent {parent.ix_entity} --> NESTING rel {rel.ix_rel} and entity {node.ix_entity}; new cm is {cm}')
                                        else:
                                            log(LOG,f'      CM does not have entity {node.ix_entity} but has parent {parent.ix_entity} --> NESTING entity {node.ix_entity}')
                                            expansion_successful = False
                                            raise Exception("WHICH REL DO WE ADD?")
                                        exclude_cms_rooted_in_entity(LOG,node.ix_entity,solution,expansion_state)
                                    else:
                                        n_max_redundancies2 += 1
                                        log(LOG,f'      CM does not have entity {node.ix_entity} but has parent {parent.ix_entity} --> CANNOT NEST due to exceeded redundancy')
                                        expansion_successful = False
                                        
                                        if TRACK_EXCLUDED:
                                            solution['error'] = f"exp {query['name']} {query['tree']} on cm {cm} adding ix_e {node.ix_entity} from {parent.ix_entity}"
                                            # excluded_solutions.append(solution)
                                            
                                        break
                                
                                else:
                                    # if parent is not None:
                                    #     log(LOG,f'      CM has neither entity {node.ix_entity} nor parent {parent.ix_entity} --> still worth trying (the query could have a branch)')
                                    # else:
                                    #     log(LOG,f'      CM does not have entity {node.ix_entity} and parent is null --> still worth trying (the query could have a branch)')
                                    expansion_successful = False
                                    print_parent = "" if parent is None else f"nor parent {parent.ix_entity} "
                                    raise Exception(f'      CM {cm} has neither entity {node.ix_entity} {print_parent}--> what are we doing here?')

                        expansion_state['current_cm_state'] = 2

                        if expansion_successful:
                            log(LOG,f"      Expansion successful; CM is now {cm}")
                            new_solutions = [solution]

                    case 2:
                        log(LOG,f'    Done with CM {cm}, moving to next one')
                        expansion_state = solution['expansion_state'][query_name]

                        if PRUNING_COST_BASED:
                            n_cost_evaluations += 1
                            # Keep cost-only collections and write plans out of
                            # the state that will undergo further expansion.
                            costed_solution = evaluate_solution(
                                solution, domain, domain_old, queries, pm,
                                include_missing_write_collections=False,
                                cost_model=cost_model,
                                queries_scale=queries_scale,
                            )
                            if best_solution is not None and costed_solution['costs']['total_cost'] >= min_cost:
                                n_pruned_costs += 1
                                log(LOG,f'    Solution is worse (and won\'t get any better) than current best -> COST-BASED PRUNING')
                                continue

                        it = expansion_state['iterator']

                        if next(it):
                            log(LOG,f"      Query isn't over yet")
                            if not (query_plan_must_be_expanded(query, expansion_state)):
                                raise Exception("Something wrong here, inconsistent information on query being over or not")
                            
                            parent, rel, node = it.get_current()
                            label = rel.properties.get("label") if rel.properties else None

                            # if cm.contains(node.ix_entity) and cm.contains_rel(rel.ix_rel):
                            #     n_abort_nonsense_join += 1
                            #     log(LOG,f"      Query would jump to another cm via join rel {rel} to ent {node.ix_entity} but current cm {cm} already has it -- this plan on this solution has no sense -- abort it")
                            #     continue

                            # solution['qps'][query['name']] ??
                            next_exact_cm = len([cm for cm in solution['cms'] if cm.ix_entity == node.ix_entity])>0
                            # if len(next_exact_cms)>0:
                            #     available_cms = next_exact_cm
                            #     log(LOG,f"      Query would jump to another cm via join rel {rel} to ent {node.ix_entity} -- there's a CM {next_exact_cm[0]} whose primary is {node.ix_entity}")
                            # else:
                            available_cms = solution['cms']
                            for cm_ix, not_visited_cm in enumerate(available_cms):
                                if cm_ix in expansion_state['visited_cms']:
                                    continue
                                if next_exact_cm and not_visited_cm.ix_entity != node.ix_entity:
                                    continue
                                log(LOG,f'      Creating a new solution where the {ix_cm}th CM is {cm} -- to be expanded by jumping to the {cm_ix}th CM')
                                new_solution = copy.deepcopy(solution)
                                new_solution['expansion_state'][query_name]['visited_rels'].append(rel.ix_rel)
                                new_solution['expansion_state'][query_name]['next_cm_to_visit'] = cm_ix
                                new_solution['expansion_state'][query_name]['join_rel'] = rel
                                new_solution['expansion_state'][query_name]['current_cm_state'] = 0
                                log(LOG,f'      Marking entity {node.ix_entity} as visited')
                                new_solutions.append(new_solution)
                            if(len(new_solutions)==0):
                                n_no_more_cms += 1
                                log(LOG,f'      No more CMs to visit -- aborting')
                                        
                                if TRACK_EXCLUDED:
                                    solution['error'] = f"no more cms for {query['name']} {query['tree']} on cm {cm} jumping to ix_e {node.ix_entity} from {parent.ix_entity}"
                                    # excluded_solutions.append(solution)
                                # print(solution['id'],solution['cms'],solution['query_combo'], solution['qps'])
                                continue
                            else:
                                n_added2 += len(new_solutions)-1

                        else:
                            log(LOG,f"      Query is done")
                            expansion_state['state'] = 'DONE'
                            new_solutions = [solution]

                        # Find all next possible CMs
                        # solution['expansion_state'][query]['current_cm_ix'] = solution['expansion_state'][query]['next_cm_to_visit']
                    
                    case _:
                        raise Exception(f"Should not be here with state {solution['expansion_state'][query_name]['current_cm_state']}")

        solutions_to_expand = new_solutions + solutions_to_expand
    
    if PRUNING_COST_BASED:
        final_solutions = [best_solution] if best_solution is not None else []

    if SAVE_TO == "DB":
        # Include the final partial batch in the measured persistence time.
        flush = getattr(result_saver, "flush", None)
        if flush is not None:
            flush_started = time.perf_counter()
            flush()
            persistence_seconds += time.perf_counter() - flush_started
    elapsed_seconds = time.perf_counter() - generation_started

    if PRINT_TIME:
        diff = time.time() - start
        n_forks = n_added1+n_added2+n_forks_trees
        n_aborts = n_abort_nonsense_join + n_cannot_add_entity + n_max_redundancies1 + n_max_redundancies2 + n_no_more_cms + n_incomplete + n_not_covering + n_pruned_compatibility + n_pruned_costs
        readable = datetime.fromtimestamp(time.time())
        readable_str = readable.strftime("%Y-%m-%d %H:%M:%S")
        print(f"[{readable_str}] After {round(diff)} I have {len(solutions_to_expand)} in the pipe, with {n_forks} forks and {n_aborts} aborts")
    else:
        n_forks = n_added1+n_added2+n_forks_trees
        n_aborts = n_abort_nonsense_join + n_cannot_add_entity + n_max_redundancies1 + n_max_redundancies2 + n_no_more_cms + n_incomplete + n_not_covering + n_pruned_compatibility + n_pruned_costs
        readable = datetime.fromtimestamp(time.time())

    stats = {
        'total_time': elapsed_seconds,
        'generation_time_seconds': max(0.0, elapsed_seconds - persistence_seconds),
        'persistence_time_seconds': persistence_seconds,
        'n_processed_states': n_processed_states,
        'n_cost_evaluations': n_cost_evaluations,
        'max_pending_states': max_pending_states,
        'best_total_cost': min_cost if math.isfinite(min_cost) else None,
        'best_found_generation_seconds': best_found_generation_seconds,
        'finished_at_ts': time.time(),
        'finished_at': readable.strftime("%Y-%m-%d %H:%M:%S"),
        'n_forks': n_forks,
        'n_added1': n_added1,
        'n_added2': n_added2,
        'n_forks_trees': n_forks_trees,
        'n_aborts': n_aborts,
        'n_abort_nonsense_join': n_abort_nonsense_join,
        'n_cannot_add_entity': n_cannot_add_entity,
        'n_max_redundancies1': n_max_redundancies1,
        'n_max_redundancies2': n_max_redundancies2,
        'n_no_more_cms': n_no_more_cms,
        'n_incomplete': n_incomplete,
        'n_not_covering': n_not_covering,
        'n_pruned_compatibility': n_pruned_compatibility,
        'n_pruned_costs': n_pruned_costs,
        'n_final': n_final
    }

    return final_solutions, stats, excluded_solutions



def get_short_name_of_entity(domain, ix_entity):
    return domain['entities'][ix_entity]['short']
