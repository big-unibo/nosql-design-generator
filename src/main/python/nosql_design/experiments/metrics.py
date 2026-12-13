from copy import deepcopy
from dataclasses import dataclass
from math import isclose
from statistics import fmean

from ..costs.models import MODEL_NAMES, create_cost_model
from ..costs.evaluate import evaluate_solution
from ..generator.search import read_plan, schema_key
from ..config import FREQUENCIES


def components(solution):
    costs = solution['costs']
    return costs['storage_cost'], costs['read_query_cost'], costs['write_query_cost']


def reweight(costs, configuration):
    storage, reads, writes = costs
    alpha, beta = FREQUENCIES[configuration]
    return storage + alpha * reads + beta * writes


def query_costs(solution):
    return {name: sum(access.get('cost', 0) for access in accesses)
            for name, accesses in solution['qps'].items()}


def same_cost(left, right):
    return isclose(left, right, rel_tol=1e-10, abs_tol=1e-10)


def percent_gap(cost, reference):
    return 100 * (cost - reference) / reference


def size(collection):
    return 1 + sum(size(child) for _, child in collection[1])


class CountSchemas:
    def __init__(self):
        self.schemas = set()

    def add_solution(self, solution):
        self.schemas.add(schema_key(solution))


@dataclass
class Plan:
    components: tuple
    joins: float
    queries: dict
    aqts: dict
    hosts: dict


class Catalogue:
    def __init__(self, old_domain, domain, queries):
        self.old_domain = old_domain
        self.domain = domain
        self.queries = queries
        self.cm2 = create_cost_model('cosmosdb')
        self.frequencies = {q['name']: q['freq'] for q in queries if q['type'] == 'r'}
        self.total_frequency = sum(self.frequencies.values())
        self.minima = {(model, mix): {} for model in MODEL_NAMES for mix in FREQUENCIES}
        self.storage_ties = {model: {} for model in MODEL_NAMES}
        self.storage_minimum = {model: float('inf') for model in MODEL_NAMES}
        self.normalized = tuple((index, ()) for index in range(len(domain['entities'])))

    def add_solution(self, solution):
        schema = schema_key(solution)
        aqts, hosts = read_plan(solution, self.domain)
        joins = sum(self.frequencies[q] * (len(hosts[q]) - 1) for q in hosts) / self.total_frequency
        cm2_plan = evaluate_solution(
            deepcopy(solution), self.domain, self.old_domain, self.queries, cost_model=self.cm2,
        )
        for model, costed in (('chenmod', solution), ('cm2', cm2_plan)):
            plan = Plan(components(costed), joins, query_costs(costed), aqts, hosts)
            for mix in FREQUENCIES:
                entries = self.minima[model, mix]
                cost = reweight(plan.components, mix)
                if schema not in entries or cost < entries[schema][0]:
                    entries[schema] = cost, plan
            self.record_ties(model, schema, plan)

    def record_ties(self, model, schema, plan):
        cost = reweight(plan.components, 'storage')
        rows = self.storage_ties[model]
        minimum = self.storage_minimum[model]
        if cost > minimum and not isclose(cost, minimum, rel_tol=1e-12):
            return
        if cost < minimum:
            self.storage_minimum[model] = cost
            for key, previous in list(rows.items()):
                if not isclose(previous, cost, rel_tol=1e-12):
                    del rows[key]
        key = schema, tuple(sorted(plan.aqts.items())), tuple(sorted(plan.hosts.items()))
        rows[key] = min(rows.get(key, cost), cost)

    def describe(self, schema):
        names = [e['short'] for e in self.domain['entities']]

        def tree(collection):
            root, children = collection
            branches = ', '.join(tree(child) for _, child in children)
            return f'{names[root]}[{branches}]' if branches else names[root]

        return ' | '.join(sorted(tree(root) for root in schema))

    def optimum(self, model, mix):
        entries = self.minima[model, mix]
        schema = min(entries, key=lambda key: entries[key][0])
        cost, plan = entries[schema]
        return {
            'schema': self.describe(schema), 'cost': cost,
            'components': dict(zip(('storage', 'read', 'write'), plan.components)),
            'aqts': plan.aqts, 'hosts': plan.hosts, 'query_costs': plan.queries,
        }

    def cohort(self, model, mix):
        entries = self.minima[model, mix]
        best = min(cost for cost, _ in entries.values())
        near = {schema for schema, (cost, _) in entries.items() if cost <= best * (1.05 + 1e-12)}

        def summarize(schemas):
            return {
                'schemas': len(schemas),
                'collections': fmean(map(len, schemas)),
                'redundancy': fmean(sum(size(c) for c in s) / len(self.domain['entities']) - 1 for s in schemas),
                'read_joins': fmean(entries[s][1].joins for s in schemas),
            }

        return {'exhaustive': summarize(entries), 'near_optimal': summarize(sorted(near))}, near

    def normalized_order(self, model, reads):
        _, plan = self.minima[model, 'storage'][self.normalized]
        return tuple(sorted(reads, key=lambda q: (-plan.queries[f'q{q}'], q)))

    def chengen_comparison(self, mix, layout):
        entries = self.minima['chenmod', mix]
        if layout not in entries:
            raise ValueError(f'No plan realizes the ChenGen layout in {mix}: {self.describe(layout)}')
        cost, plan = entries[layout]
        optimum = self.optimum('chenmod', mix)
        return {'configuration': mix, 'optimum': optimum['cost'], 'chengen': cost,
                'excess_percent': percent_gap(cost, optimum['cost']),
                'optimal_schema': optimum['schema'], 'chengen_schema': self.describe(layout),
                'optimal_query_costs_at_base_frequencies': optimum['query_costs'],
                'chengen_query_costs_at_base_frequencies': plan.queries}

    def near_optimal(self):
        rows = []
        storage_optimum = min(self.minima['cm2', 'storage'], key=lambda s: self.minima['cm2', 'storage'][s][0])
        for mix in FREQUENCIES:
            by_model, sets = {}, {}
            for model in MODEL_NAMES:
                cohort, sets[model] = self.cohort(model, mix)
                by_model[model] = {**cohort, 'optimum': self.optimum(model, mix)}
            a, b = sets.values()
            rows.append({'configuration': mix, **by_model, 'jaccard': len(a & b) / len(a | b),
                         'cm2_storage_schema_cost_ratio': self.minima['cm2', mix][storage_optimum][0]
                         / by_model['cm2']['optimum']['cost']})
        return rows
