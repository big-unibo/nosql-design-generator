import argparse
from pathlib import Path

from .chengen import DEFAULT_JAR, run_chen
from .config import FREQUENCIES
from .costs.models import MODEL_NAMES
from .generator.search import search
from .output import Output, output_run, print_json
from .workloads.prepare import READ_IDS, validate_reads


def query_ids(value):
    try:
        return tuple(int(item) for item in value.split(','))
    except ValueError as error:
        raise argparse.ArgumentTypeError('Use comma-separated query IDs, e.g. 1,2,3') from error


def workload_options(parser):
    parser.add_argument('case', choices=READ_IDS)
    parser.add_argument('--queries', type=query_ids, required=True, help='Read query IDs in processing order')
    parser.add_argument('--configuration', choices=FREQUENCIES, default='storage')


def main(argv=None):
    parser = argparse.ArgumentParser(description='Run the NoSQL generator or the ChenGen baseline.')
    commands = parser.add_subparsers(dest='command', required=True)
    generate = commands.add_parser('generate', help='Explore a workload')
    workload_options(generate)
    generate.add_argument('--model', choices=MODEL_NAMES, required=True)
    generate.add_argument('--ba', action=argparse.BooleanOptionalAction, default=True)
    generate.add_argument('--search', choices=('exh', 'bb'), default='bb')
    generate.add_argument('--db-config', type=Path, help='Connection JSON for PostgreSQL output')
    chen = commands.add_parser('chen', help='Run ChenGen and print the proposed layout')
    workload_options(chen)
    chen.add_argument('--jar', type=Path, default=DEFAULT_JAR)

    args = parser.parse_args(argv)
    try:
        reads = validate_reads(args.case, args.queries)
        if args.command == 'chen':
            print_json(run_chen(args.case, reads, args.configuration, args.jar))
            return
        parameters = {'case': args.case, 'reads': reads, 'configuration': args.configuration,
                      'model': args.model, 'ba': args.ba, 'search': args.search}
        def make_sink(_, domain, __):
            return Output(domain, emit)

        with output_run(parameters, args.db_config) as (emit, finish):
            _, stats, sink = search(args.case, reads, args.configuration, args.model, args.ba,
                                    args.search == 'bb', make_sink)
            finish({**stats, 'distinct_schemas': len(sink.schemas), 'best_position': sink.best_position})
    except (OSError, ValueError) as error:
        parser.exit(1, f'{error}\n')
