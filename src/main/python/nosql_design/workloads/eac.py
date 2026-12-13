"""Translate the EAC .info input into the existing generation engine's objects."""

import csv
from pathlib import Path

from ..generator.structures import Node


def load_eac(path):
    """Read the four .info sections, retaining query order and duplicate shapes.

    Attribute multiplicities follow the Java .info reader: an unqualified type
    has multiplicity one. Foreign keys point from the one side to the many side
    in the engine's domain representation.
    """
    sections = [[]]
    for raw in Path(path).read_text(encoding='utf-8-sig').splitlines():
        line = raw.strip()
        if not line or line.startswith('#'):
            continue
        if line == '-':
            sections.append([])
        else:
            sections[-1].append(next(csv.reader([line], skipinitialspace=True)))
    if len(sections) != 4 or any(len(section) < 2 for section in sections):
        raise ValueError('EAC input requires entity, attribute, relationship and query sections')
    entities, relationships, updates = {}, {}, {}
    for name, cardinality, frequency in sections[0][1:]:
        if name in entities:
            raise ValueError(f'Duplicate entity: {name}')
        entities[name] = {'name': name, 'card': int(cardinality), 'attr': {}}
        updates[name] = float(frequency)
    foreign = {}
    types = {'int': 'int', 'float': 'float', 'string': 'str', 'date': 'date', 'boolean': 'bool'}
    for row in sections[1][1:]:
        name, attribute, kind, distinct, key, *reference = row
        base, _, multiplicity = kind.partition('-')
        if attribute in entities[name]['attr'] or key not in ('y', 'n'):
            raise ValueError(f'Invalid attribute: {name}.{attribute}')
        entities[name]['attr'][attribute] = {
            'card': int(distinct) or entities[name]['card'], 'type': types[base],
            'len': int(multiplicity) if multiplicity else 1, 'pk': key == 'y',
            'fk': bool(reference and reference[0]),
        }
        if reference and reference[0]:
            foreign[(name, reference[0])] = attribute
    for row in sections[2][1:]:
        if len(row) != 10:
            raise ValueError('Relationship attributes are not supported by the EAC adapter')
        name, left, _, avg_left, max_left, right, _, avg_right, _, fk = row
        if float(avg_right) != 1 or (left, name) not in foreign or foreign[(left, name)] != fk:
            raise ValueError(f'EAC relationship must be many-to-one with its declared FK: {name}')
        primary_keys = [attribute for attribute, info in entities[right]['attr'].items()
                        if info['pk'] and not info['fk']]
        if len(primary_keys) != 1:
            raise ValueError(f'Expected one primary key for {right}')
        relationships[name] = {'from': right, 'to': left, 'fromAtt': primary_keys[0],
                               'toAtt': fk, 'avgCard': float(avg_left), 'maxCard': float(max_left)}
        entities[left]['attr'][fk]['card'] = entities[right]['card']
    domain = {'entities': entities, 'relationships': relationships}
    entity_ids = {name: index for index, name in enumerate(entities)}
    relationship_ids = {name: index for index, name in enumerate(relationships)}
    queries = []
    for row in sections[3][1:]:
        if len(row) != 5:
            raise ValueError('EAC queries must have five columns and no LIMIT')
        name, frequency, projection, paths, predicates = row
        name = name.lower()
        if name in {query['name'] for query in queries}:
            raise ValueError(f'Duplicate query name: {name}')
        nodes, links, root = {}, [], None
        for path in paths.split(';'):
            tokens = path.split('.')
            if len(tokens) % 2 != 1:
                raise ValueError(f'Invalid query path: {path}')
            root = root or tokens[0]
            for entity in tokens[::2]:
                nodes.setdefault(entity, Node(entity_ids[entity]))
            for source, rel, target in zip(tokens[::2], tokens[1::2], tokens[2::2]):
                relation = relationships[rel]
                if {source, target} != {relation['from'], relation['to']}:
                    raise ValueError(f'Query path does not match relationship {rel}')
                link = (source, rel, target)
                if link not in links:
                    links.append(link)
        for source, rel, target in links:
            nodes[source].add_child(nodes[target], relationship_ids[rel])
        visited = set()

        def visit(entity):
            if entity in visited:
                raise ValueError(f'Query {name} is not a tree')
            visited.add(entity)
            for source, _, target in links:
                if source == entity:
                    visit(target)

        visit(root)
        if visited != set(nodes) or set(projection.split(';')) != set(nodes):
            raise ValueError(f'Query {name} must project its complete connected tree')
        for predicate in predicates.split(';') if predicates else []:
            entity, attribute, matching_keys = predicate.split('.')
            if attribute not in entities[entity]['attr']:
                raise ValueError(f'Unknown predicate attribute: {entity}.{attribute}')
            nodes[entity].add_sel_pred([entity, attribute, int(matching_keys)])
        queries.append({'name': name, 'tree': nodes[root], 'freq': float(frequency), 'type': 'r'})
    return domain, queries, updates
