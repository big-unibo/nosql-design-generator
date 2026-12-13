from copy import deepcopy

from ..generator.structures import Node
from ..workloads.domain import convert_domain_format_from_old_to_new
from .estimates import costNumDocs, getPkOfEntity, get_write_replication_factor
from .models import resolve_cost_model


def convert_cm_to_cost_model_format(solution, domain):
    names_map = {i: e['short'] for i,e in enumerate(domain['entities'])}
    for cm in solution['cms']:
        cm.set_formatted(cm.to_nested_dict(names_map))
    for query_name in solution['qps']:
        for ap in solution['qps'][query_name]:
            ap['c'] = solution['cms'][ap['cm']].formatted
    return solution


def add_indexes_to_solution(solution, domain, use_indexes=True):
    for cm in solution['cms']:
        cm.reset_indexes()

    for query_name in solution['qps']:
        for ap in solution['qps'][query_name]:
            cm = solution['cms'][ap['cm']]
            entity = domain['entities'][cm.ix_entity]
            ap['ix'] = []
            ap['r'] = None if ap['join_rel'] is None else domain['relationships'][ap['join_rel']]['name']
            ap['sp'] = ap['sel_pred']
            if use_indexes and len(ap['sel_pred'])>0:
                ix = [(ent, att) for ent, att, card in ap['sel_pred']]
                cm.add_index(ix)
                ap['ix'] = ix
    return solution


def prepare_write_queries_for_costs(solution, domain, domain_old, queries, include_missing_write_collections=True, replication_estimator=None):
    """Build independent root writes on a copy, leaving generation untouched.

    A write's tree root identifies the entity being updated; freq counts
    single-instance writes. Each derived AP writes one root document, with
    its effective frequency accounting for the copies of that instance.
    """
    writes = [query for query in queries if query['type'] != 'r']
    if not writes:
        return solution

    solution = deepcopy(solution)
    for query in writes:
        ix_entity = query['tree'].ix_entity
        collections = []
        for position, cm in enumerate(solution['cms']):
            copies = (replication_estimator or get_write_replication_factor)(cm, ix_entity, domain)
            if copies is not None:
                collections.append((position, copies))
        if not collections and include_missing_write_collections:
            collections.append((len(solution['cms']), 1))
            solution['cms'].append(Node(ix_entity))

        # Keep the logical query name for reporting/persistence. The APs below
        # are separate write queries, not successive steps joined together.
        logical_query = deepcopy(query)
        logical_query.pop('annotated_trees', None)
        solution.setdefault('query_combo', {})[query['name']] = logical_query
        aps = []
        for position, copies in collections:
            cm = solution['cms'][position]
            root_short = domain['entities'][cm.ix_entity]['short']
            predicate = [[root_short, getPkOfEntity(domain_old, root_short), 1]]
            aps.append({
                'cm': position, 'join_rel': None, 'jp': None,
                'sel_pred': predicate,
                'freq': query['freq'] * copies,
                'replication_factor': copies,
            })
            if query['name'] not in cm.entry_point_for:
                cm.entry_point_for.append(query['name'])
        solution.setdefault('qps', {})[query['name']] = aps
    return solution


def calculate_costs(solution, domain, queries, pm=None, concise=False, queries_scale=1, cost_model_version=2, print_costs=False, print_concise=False, generation_domain=None, include_missing_write_collections=True, cost_model='cosmosdb'):
    """Estimate accesses and price them with a configured policy or a legacy model name."""
    model = resolve_cost_model(cost_model, pm, cost_model_version)
    # Direct callers and the preprocessing wrapper share the same preparation,
    # including repeated evaluations of an already costed design.
    if generation_domain is None:
        generation_domain = convert_domain_format_from_old_to_new(domain)
    solution = prepare_write_queries_for_costs(
        solution, generation_domain, domain, queries, include_missing_write_collections, model.write_replication,
    )
    solution = add_indexes_to_solution(solution, generation_domain, use_indexes=model.uses_indexes)
    solution = convert_cm_to_cost_model_format(solution, generation_domain)
        
    read_query_cost = 0
    write_query_cost = 0
    storage_cost = 0
    cost_unit = model.cost_unit

    if print_costs and not print_concise:
        print(f"\nSOLUTION {solution['id']}")
    for cm in solution['cms']:
        cm_storage_cost = model.storage_cost(domain, cm)
        storage_cost += cm_storage_cost
        if print_costs and not print_concise:
            print(f'Collection {cm} storage costs: {cm_storage_cost:.4f}{cost_unit}')
        cm.set_storage_cost(cm_storage_cost)

    for query_name in solution['qps']:
        
        qp = dict()
        qp['freq'] = [q for q in queries if q['name']==query_name][0]['freq']
        qp['type'] = [q for q in queries if q['name']==query_name][0]['type']
        qp['aps'] = solution['qps'][query_name]

        if qp['type'] == 'r':
            model.estimate_reads(domain,qp)

        for ap in qp['aps']:
            ap_qp = qp
            if qp['type'] != 'r':
                ap_qp = {'type': qp['type'], 'freq': ap['freq'], 'aps': [ap]}
                costNumDocs(domain, ap_qp)
            ap_cost = model.access_cost(domain, ap_qp, ap, queries_scale)

            if(qp['type']=="r"):
                read_query_cost += ap_cost
            else:
                write_query_cost += ap_cost

            if print_costs and not print_concise:
                print(f'Query {query_name} on {ap["c"]} costs: {ap_cost:.4f}{cost_unit}\t({ap["n_doc"]:.0f} n_doc, {ap["n_res"]:.0f} n_res, {ap["n_ix"]:.0f} n_ix)')
            
            # print(f'Query {query_name} ({getQueryPaperName(qp_name)}) on collection {getColName(cols, ap["c"])} costs: {ap_cost:.4f} $')
            
            ap['cost'] = ap_cost
        qp['cost'] = sum(ap['cost'] for ap in qp['aps'])

    if print_costs:
        if print_concise:
            print(f'Solution [{solution["id"]}] Read: {read_query_cost:.4f}{cost_unit}\tWrite: {write_query_cost:.4f}{cost_unit}\tStorage: {storage_cost:.4f}{cost_unit}\tTotal: {read_query_cost + write_query_cost + storage_cost:.4f}{cost_unit}')
        else:
            print(f'- Totals - Read: {read_query_cost:.4f}{cost_unit}\tWrite: {write_query_cost:.4f}{cost_unit}\tStorage: {storage_cost:.4f}{cost_unit}\tTotal: {read_query_cost + write_query_cost + storage_cost:.4f}{cost_unit}')
    
    solution['costs'] = {
        'read_query_cost': read_query_cost,
        'write_query_cost': write_query_cost,
        'storage_cost': storage_cost,
        'total_cost': read_query_cost + write_query_cost + storage_cost
    }

    return solution


def evaluate_solution(sol, domain, domain_old, queries, pm=None, print_costs=False, print_concise=False, include_missing_write_collections=True, cost_model='cosmosdb', queries_scale=1):
    return calculate_costs(
        sol, domain_old, queries, pm, print_costs=print_costs,
        print_concise=print_concise, generation_domain=domain,
        include_missing_write_collections=include_missing_write_collections,
        cost_model=cost_model,
        queries_scale=queries_scale,
    )
