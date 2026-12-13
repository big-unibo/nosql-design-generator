from copy import deepcopy

from ..config import FREQUENCIES, RESOURCES
from ..generator.enumeration import annotate_queries, get_domain_as_graph, initialize_allowed_redundancies
from .domain import convert_domain_format_from_old_to_new, initialize_write_queries, scale_domain
from .eac import load_eac
from .onlinestore import domain as onlinestore, initialize_query_onlinestore

READ_IDS = {'eac': (1, 2, 3, 5), 'onlinestore': (1, 2, 3, 4, 5, 6)}


def validate_reads(case, reads):
    if not reads or len(set(reads)) != len(reads) or not set(reads) <= set(READ_IDS[case]):
        raise ValueError(f"{case} needs distinct query IDs from {READ_IDS[case]}")
    return tuple(reads)


def prepare(case, reads, configuration):
    reads = validate_reads(case, reads)
    if case == 'eac':
        source, all_reads, updates = load_eac(RESOURCES / 'workloads/eac.info')
        old_domain = scale_domain(source, 1)
        domain = convert_domain_format_from_old_to_new(old_domain)
        writes = initialize_write_queries(domain)
        for query in writes:
            query['freq'] = updates[domain['entities'][query['tree'].ix_entity]['short']]
    else:
        old_domain = scale_domain(onlinestore, 1)
        domain = convert_domain_format_from_old_to_new(old_domain)
        all_reads, writes = initialize_query_onlinestore(sorted(reads), domain)

    by_name = {query['name'].lower(): query for query in all_reads}
    queries = [deepcopy(by_name[f'q{identifier}']) for identifier in reads] + writes
    read_scale, write_scale = FREQUENCIES[configuration]
    for query in queries:
        query['freq'] *= read_scale if query['type'] == 'r' else write_scale
    initialize_allowed_redundancies(queries, domain)
    get_domain_as_graph(domain)
    annotate_queries(queries, False)
    return old_domain, domain, queries
