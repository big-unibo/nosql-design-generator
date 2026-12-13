"""Cost-model policies and access estimates, independent of solution enumeration.

The evaluator prepares collections, predicates, joins and replicated writes once.
Each policy owns its parameters, multiplicity semantics and access prices.
"""

from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field, replace
from math import floor, prod
from functools import lru_cache

from .estimates import (
    calculateApCost, costNumDocs, find_relationship_path, getDocSpace, getIxType,
    getRootOfColl, get_write_replication_factor, monetaryCostColl,
)


@lru_cache(maxsize=128)
def _chen_domain_weights(relationships):
    import networkx as nx
    graph = nx.Graph()
    for _, source, target, cardinality in relationships:
        graph.add_edge(source, target, source=source, cardinality=floor(cardinality+.5))
    tree = nx.is_forest(graph) if graph else True
    tree = tree and graph.number_of_edges() == len(relationships)
    weights = {}
    for source, paths in nx.all_pairs_shortest_path(graph):
        for target, path in paths.items():
            weights[source, target] = prod(graph[left][right]['cardinality']
                                          for left, right in zip(path,path[1:])
                                          if graph[left][right]['source'] == left)
    return weights, tree


def _chen_weights(domain):
    return _chen_domain_weights(tuple(sorted((name,rel['from'],rel['to'],rel['avgCard'])
                                            for name,rel in domain['relationships'].items())))


def chen_entry_entity(domain, root, predicates):
    """The initial lookup identifies one instance at its predicate entity.

    If that entity is embedded under another physical root, Java's relationship
    multiplicities count the root documents containing it. Prefer an own key
    and the cheapest available access point, as for the native initial QPG.
    """
    candidates = {entity for entity, attribute, *_ in predicates
                  if domain['entities'][entity]['attr'][attribute].get('pk')
                  and not domain['entities'][entity]['attr'][attribute].get('fk')}
    candidates = candidates or {predicate[0] for predicate in predicates} or {root}
    weights, _ = _chen_weights(domain)
    def weight(entity):
        return 1 if entity == root else weights[entity, root]
    return min(candidates, key=lambda entity: (weight(entity), entity != root, entity))


@dataclass(frozen=True)
class DocumentSizes:
    boolean_bytes: float
    character_bytes: float
    date_bytes: float
    integer_bytes: float
    float_bytes: float
    document_overhead_bytes: float

    @classmethod
    def from_legacy(cls, values):
        return cls(*(values[key] for key in ('bool', 'str', 'date', 'int', 'float', 'docOverhead')))

    def to_legacy(self):
        return dict(zip(('bool', 'str', 'date', 'int', 'float', 'docOverhead'), asdict(self).values()))


@dataclass(frozen=True)
class CosmosDBPrices:
    minimum_read_cost: float
    minimum_write_cost: float
    index_read_cost_per_byte: float
    document_read_cost_per_byte: float
    document_write_cost_per_byte: float
    storage_cost_per_byte: float
    ru_price: float

    @classmethod
    def from_legacy(cls, values, ru_price):
        return cls(*(values[key] for key in (
            'min_qr', 'min_qw', 'usd_ix', 'usd_doc_r', 'usd_doc_w', 'usd_s',
        )), ru_price)

    def to_legacy(self):
        return dict(zip(
            ('min_qr', 'min_qw', 'usd_ix', 'usd_doc_r', 'usd_doc_w', 'usd_s'),
            (self.minimum_read_cost, self.minimum_write_cost, self.index_read_cost_per_byte,
             self.document_read_cost_per_byte, self.document_write_cost_per_byte,
             self.storage_cost_per_byte),
        ))


@dataclass(frozen=True)
class CosmosDBParameters:
    document_sizes: DocumentSizes
    prices: CosmosDBPrices
    version: int = 2

    def __post_init__(self):
        if self.version not in (0, 1, 2):
            raise ValueError('Unsupported CosmosDB cost-model version')

    @classmethod
    def from_legacy(cls, values, ru_price, version=2):
        return cls(DocumentSizes.from_legacy(values), CosmosDBPrices.from_legacy(values, ru_price), version)


def default_cosmosdb_parameters():
    # Read defaults only when constructing a model. Each instance subsequently
    # owns immutable values, unaffected by edits to the old global dictionaries.
    from .cm2_parameters import cosmosdb, pm
    return CosmosDBParameters.from_legacy(pm, cosmosdb['p_RU'])


def cosmosdb_query_cost_functions(version, prices, ru_parameters, ix_type=None):
    """Historical V0/V1/V2 formulas, also used by the notebook compatibility API."""
    if version not in (0, 1, 2):
        raise ValueError('Unsupported CosmosDB cost-model version')
    if version == 2 and ix_type == 'unique':
        index_read = lambda num, size: (num * size * prices['usd_ix']) + (num * ru_parameters['p_RU'] / 10)
    else:
        index_read = lambda num, size: num * size * prices['usd_ix']
    if version == 0:
        document_read = lambda num, size: num * size * prices['usd_doc_r']
    else:
        document_read = lambda num, size: min(2000000 / size, num) * size * prices['usd_doc_r']
    return index_read, document_read, lambda num, size: num * size * prices['usd_doc_w']


class CostModel(ABC):
    """Implement these operations to add a model without changing the evaluator.

    access_cost receives n_doc/n_ix/n_res and an effective frequency: write
    replication is already included. CosmosDB-specific adjustments belong here,
    not in the shared estimation pipeline.
    """

    name: str
    cost_unit = ''
    uses_indexes = True

    def estimate_reads(self, domain, query):
        costNumDocs(domain, query)

    def write_replication(self, collection, entity, domain):
        return get_write_replication_factor(collection, entity, domain)

    @abstractmethod
    def storage_cost(self, domain, collection):
        pass

    @abstractmethod
    def access_cost(self, domain, query, access, queries_scale):
        pass

    @abstractmethod
    def pricing_snapshot(self):
        """Return JSON-compatible prices for experiment_run, without shared state."""
        pass

    def configuration_snapshot(self):
        return {'name': self.name, 'parameters': self.pricing_snapshot()}

    @classmethod
    def from_configuration(cls, parameters):
        return cls(parameters) if parameters else cls()

    @classmethod
    def from_legacy_parameters(cls, parameters, version):
        return cls()


@dataclass(frozen=True)
class CosmosDBCostModel(CostModel):
    parameters: CosmosDBParameters = field(default_factory=default_cosmosdb_parameters)

    name = 'cosmosdb'
    cost_unit = ' $'

    @classmethod
    def from_configuration(cls, parameters):
        return cls(CosmosDBParameters(
            document_sizes=DocumentSizes(**parameters['document_sizes']),
            prices=CosmosDBPrices(**parameters['prices']), version=parameters['version'],
        ))

    @classmethod
    def from_legacy_parameters(cls, parameters, version):
        from .cm2_parameters import cosmosdb, pm
        if parameters is None:
            parameters = pm
        # Preserve the original calculate_costs(..., pm) semantics exactly:
        # sizes and minimum charges used the argument, byte prices used globals.
        # New code should pass a configured model instead of this legacy argument.
        prices = CosmosDBPrices.from_legacy(pm, cosmosdb['p_RU'])
        prices = replace(prices, minimum_read_cost=parameters['min_qr'],
                         minimum_write_cost=parameters['min_qw'])
        return cls(CosmosDBParameters(DocumentSizes.from_legacy(parameters), prices, version))

    def pricing_snapshot(self):
        return {**self.parameters.document_sizes.to_legacy(), **self.parameters.prices.to_legacy()}

    def configuration_snapshot(self):
        return {'name': self.name, 'parameters': asdict(self.parameters)}

    def storage_cost(self, domain, collection):
        sizes = self.parameters.document_sizes.to_legacy()
        document_space = getDocSpace(domain, sizes, [collection.ix_entity, collection.formatted], indexes=None)
        # Index storage was excluded by the historical model and remains excluded.
        return monetaryCostColl(document_space, 0, lambda size: size * self.parameters.prices.storage_cost_per_byte)

    def access_cost(self, domain, query, access, queries_scale):
        parameters = self.pricing_snapshot()
        prices = self.parameters.prices
        functions = cosmosdb_query_cost_functions(
            self.parameters.version, prices.to_legacy(), {'p_RU': prices.ru_price},
            ix_type=getIxType(domain, parameters, access),
        )
        # This preserves the >1,000 index-entry adjustment and the original
        # byte-size/floor arithmetic in calculateApCost. Other policies bypass it.
        return calculateApCost(domain, parameters, queries_scale, None, query, access, *functions)


@dataclass(frozen=True)
class ChenCostModel(CostModel):
    name = 'chen'
    uses_indexes = False

    @classmethod
    def from_configuration(cls, parameters):
        model = cls()
        if parameters != model.pricing_snapshot():
            raise ValueError('Chen has fixed document-count weights; use queries_scale to scale the workload')
        return model

    def storage_cost(self, domain, collection):
        return 0

    def write_replication(self, collection, entity, domain):
        return get_write_replication_factor(collection, entity, domain, distinct_parents=False)

    def estimate_reads(self, domain, query):
        """Java calCr: one identified instance, then relationship fan-outs.

        Read costs are multiplicities from the initial access point to the
        root of each accessed collection. Selection predicates and Cardenas
        do not enter Java's CostCalculator.calWeightFromRoot. Build the path
        from the actual collections and joins, retaining the selected edges.
        """
        if not query['aps']:
            return
        weights, tree = _chen_weights(domain)
        if tree:
            initial = chen_entry_entity(domain, getRootOfColl(query['aps'][0]['c']), query['aps'][0]['sp'])
            for access in query['aps']:
                root = getRootOfColl(access['c'])
                operations = 1 if initial == root else weights[initial, root]
                access.update(n_doc=operations, n_res=operations, n_ix=0, ix=[],
                              sps=list(access['sp']), isps=[])
            query['n_doc'] = sum(access['n_doc'] for access in query['aps'])
            query['n_ix'] = 0
            return
        import networkx as nx
        graph = nx.Graph()

        def collection_edges(collection):
            root = getRootOfColl(collection)
            graph.add_node(root)
            for child, nested in (collection[root] or {}).items():
                matches = [rel for rel in domain['relationships'].values()
                           if {rel['from'], rel['to']} == {root, child}]
                if len(matches) != 1:
                    raise ValueError('Chen needs an unambiguous relationship for each collection edge')
                graph.add_edge(root, child, relationship=matches[0])
                collection_edges({child: nested})

        for access in query['aps']:
            collection_edges(access['c'])
            if access.get('r') is not None:
                rel = domain['relationships'][access['r']]
                graph.add_edge(rel['from'], rel['to'], relationship=rel)
        for name in query.get('join_relationships', []):
            rel = domain['relationships'][name]
            graph.add_edge(rel['from'], rel['to'], relationship=rel)
        if not query['aps']:
            return
        initial = chen_entry_entity(domain, getRootOfColl(query['aps'][0]['c']), query['aps'][0]['sp'])
        for access in query['aps']:
            path = nx.shortest_path(graph, initial, getRootOfColl(access['c']))
            operations = 1
            for source, target in zip(path, path[1:]):
                rel = graph[source][target]['relationship']
                if source == rel['from']:
                    operations *= floor(rel['avgCard'] + .5)
            access.update(n_doc=operations, n_res=operations, n_ix=0, ix=[],
                          sps=list(access['sp']), isps=[])
        query['n_doc'] = sum(access['n_doc'] for access in query['aps'])
        query['n_ix'] = 0

    def access_cost(self, domain, query, access, queries_scale):
        # Java counts aggregate accesses and has no index/storage charge.
        access['ix'] = []
        access['n_ix'] = 0
        return queries_scale * query['freq'] * access['n_doc']

    def pricing_snapshot(self):
        return {'read_document': 1, 'write_document': 1, 'storage': 0, 'index': 0}


# Register future policies (e.g. Firestore) here. They can share DocumentSizes
# without acquiring CosmosDB RU pricing, read caps or index-entry adjustments.
MODEL_NAMES = {'cm2': 'cosmosdb', 'chenmod': 'chen'}
COST_MODELS = {'cosmosdb': CosmosDBCostModel, 'chen': ChenCostModel}


def normalize_cost_model(cost_model):
    if not isinstance(cost_model, str) or cost_model.lower() not in COST_MODELS:
        raise ValueError(f"cost_model must be one of: {', '.join(COST_MODELS)}")
    return cost_model.lower()


def create_cost_model(name, parameters=None):
    model_type = COST_MODELS[normalize_cost_model(name)]
    return model_type() if parameters is None else model_type(parameters)


def resolve_cost_model(model, legacy_parameters, version):
    if isinstance(model, CostModel):
        return model
    return COST_MODELS[normalize_cost_model(model)].from_legacy_parameters(legacy_parameters, version)
