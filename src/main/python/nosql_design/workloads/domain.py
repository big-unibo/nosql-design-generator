from copy import deepcopy
import math

from ..generator.structures import Node


def convert_domain_format_from_old_to_new(domain_old):
    domain2 = {'entities': [], 'relationships': []}
    for short,info in domain_old['entities'].items():
        ob = dict()
        ob['type'] = 'entity'
        ob['short'] = short
        for k,v in info.items():
            ob[k] = v
        domain2['entities'].append(ob)
    for short,info in domain_old['relationships'].items():
        ob = dict()
        ob['type'] = 'relationship'
        ob['name'] = short
        for k,v in info.items():
            ob[k] = v
        domain2['relationships'].append(ob)

    return domain2


def scale_domain(domain, storage_scale):
    """Scale entity populations on a copy, keeping keys and references coherent.

    Non-key attribute cardinalities and relationship fan-outs stay unchanged.
    Both the generation and cost-model domain formats are accepted.
    """
    if not math.isfinite(storage_scale) or storage_scale <= 0:
        raise ValueError('storage_scale must be finite and greater than zero')
    scaled = deepcopy(domain)
    if storage_scale == 1:
        return scaled
    entities = scaled['entities']
    if isinstance(entities, list):
        entities = {entity['short']: entity for entity in entities}
    for entity in entities.values():
        entity['card'] *= storage_scale
        for attribute in entity['attr'].values():
            if attribute['pk'] and not attribute['fk']:
                attribute['card'] *= storage_scale

    relationships = scaled['relationships']
    if isinstance(relationships, dict):
        relationships = relationships.values()
    for relationship in relationships:
        source = entities[relationship['from']]['attr'][relationship['fromAtt']]
        destination = entities[relationship['to']]['attr'][relationship['toAtt']]
        destination['card'] = source['card']
    return scaled


def initialize_write_queries(domain):
    """Create one single-instance primary-key write per domain entity."""
    if isinstance(domain['entities'], dict):
        domain = convert_domain_format_from_old_to_new(domain)
    writes = []
    for ix_entity, entity in enumerate(domain['entities']):
        primary_key = next((
            name for name, attribute in entity['attr'].items()
            if attribute['pk'] and not attribute['fk']
        ), None)
        if primary_key is None:
            raise ValueError(f"Entity {entity['short']} has no primary key")
        tree = Node(ix_entity)
        tree.add_sel_pred([entity['short'], primary_key, 1])
        writes.append({'name': f"w_{entity['short']}", 'tree': tree, 'freq': 1, 'type': 'w'})
    return writes
