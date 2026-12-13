from contextlib import redirect_stdout
import sys

from ..costs.models import MODEL_NAMES, create_cost_model
from .enumeration import generate_combinations_of_single_entity_cms, main_generation
from ..workloads.prepare import prepare


def search(case, reads, configuration, model, ba, pruning, make_sink):
    old_domain, domain, queries = prepare(case, reads, configuration)
    cost_model = create_cost_model(MODEL_NAMES[model])
    sink = make_sink(old_domain, domain, queries)
    # The engine streams costed plans through the saver callback.
    with redirect_stdout(sys.stderr):
        best, stats, _ = main_generation(
            generate_combinations_of_single_entity_cms(domain), queries, domain,
            PRINT_TIME=False, BEST_ASSIGNMENT=ba, SAVE_TO='DB',
            result_saver=sink, PRUNING_COST_BASED=pruning, FORGET_SOLUTIONS=True,
            domain_old=old_domain, cost_model=cost_model,
        )
    return best, stats, sink


def collection_key(root):
    return root.ix_entity, tuple(sorted((edge.ix_rel, collection_key(edge.to)) for edge in root.edges))


def schema_key(solution):
    # The paper counts distinct physical schemas, independently of branch order.
    return tuple(sorted({collection_key(root) for root in solution['cms']}))


def layout_key(layout, domain, queries):
    names = {entity['name']: i for i, entity in enumerate(domain['entities'])}
    relationships = {edge['name']: i for i, edge in enumerate(domain['relationships'])}
    present = set()

    def convert(node):
        entity = names[node['entity']]
        present.add(entity)
        children = [(relationships[edge['relationship']], convert(edge['to'])) for edge in node['edges']]
        return entity, tuple(sorted(children))

    collections = {convert(root) for root in layout['collections']}
    write_targets = {q['tree'].ix_entity for q in queries if q['type'] == 'w'}
    collections.update((target, ()) for target in write_targets - present)
    return tuple(sorted(collections))


def read_plan(solution, domain):
    names = [e['short'] for e in domain['entities']]
    edges = [r['name'] for r in domain['relationships']]

    def annotated_tree(root):
        labels = {}

        def visit(node):
            for edge in node.edges:
                labels[edges[edge.ix_rel]] = (edge.properties or {}).get('label')
                visit(edge.to)

        visit(root)
        return names[root.ix_entity], tuple(sorted(labels.items()))

    reads = {name: query for name, query in solution['query_combo'].items() if query['type'] == 'r'}
    aqts = {name: annotated_tree(query['tree']) for name, query in reads.items()}
    hosts = {name: tuple(names[solution['cms'][access['cm']].ix_entity] for access in solution['qps'][name])
             for name in reads}
    return aqts, hosts
