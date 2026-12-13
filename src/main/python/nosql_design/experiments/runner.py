import argparse
from collections import defaultdict
from itertools import permutations
import json
from pathlib import Path
from statistics import fmean, stdev
import sys

from ..chengen import DEFAULT_JAR, run_chen
from .metrics import Catalogue, CountSchemas, percent_gap, same_cost
from ..cli import query_ids
from ..generator.search import layout_key, search
from ..config import FREQUENCIES, ONLINESTORE_ORDER_SAMPLE, PAPER_WORKLOADS, RESOURCES, ROOT
from ..costs.models import MODEL_NAMES
from ..workloads.prepare import READ_IDS


def load(path):
    return json.loads(path.read_text(encoding='utf-8'))


def write(path, value):
    temp = path.with_suffix('.tmp')
    temp.write_text(json.dumps(value, indent=2, allow_nan=False) + '\n', encoding='utf-8')
    temp.replace(path)


def count_search(case, order, mix, model, ba=True, pruning=True):
    _, stats, sink = search(case, order, mix, model, ba, pruning, lambda *_: CountSchemas())
    return {'states': stats['n_processed_states'], 'plans': stats['n_final'],
            'schemas': len(sink.schemas), 'seconds': stats['generation_time_seconds'],
            'optimum': stats['best_total_cost'], 'best_found_seconds': stats['best_found_generation_seconds']}


def catalogue(case, reads, ba):
    _, stats, sink = search(case, reads, 'storage', 'chenmod', ba, False, Catalogue)
    return sink, {'states': stats['n_processed_states'], 'plans': stats['n_final'],
                  'schemas': len(sink.minima['chenmod', 'storage']),
                  'seconds': stats['generation_time_seconds'], 'optimum': stats['best_total_cost']}


def query_orders(case, reads, full, sample):
    if case == 'eac':
        return list(permutations(reads))
    if reads not in sample:
        return []
    orders = {reads, tuple(reversed(reads))}
    orders.update((q, *(other for other in reads if other != q)) for q in reads)
    orders.update(full.normalized_order(cost_model, reads) for cost_model in MODEL_NAMES)
    return sorted(orders)


def profiles(catalogue, model):
    return {aqt for _, aqt, _ in catalogue.storage_ties[model]}


def run_workload(case, reads, jar, include_orders, order_sample):
    full, exh = catalogue(case, reads, True)
    eac = case == 'eac'
    baselines = {'chenmod': exh, 'cm2': count_search(case, reads, 'storage', 'cm2', pruning=False) if eac else exh}
    baseline_off, exh_off = catalogue(case, reads, False) if eac else (full, exh)
    near = full.near_optimal()
    chengen, pruning, orders, ba = [], [], [], []
    for model in MODEL_NAMES:
        before, after = baseline_off.optimum(model, 'storage'), full.optimum(model, 'storage')
        if eac:
            ba.append({'model': model, 'schemas_on': exh['schemas'], 'schemas_off': exh_off['schemas'],
                       'plans_on': exh['plans'], 'plans_off': exh_off['plans'],
                       'minimum_increase_percent': percent_gap(after['cost'], before['cost']),
                       'shared_optimal_aqt_profile': bool(profiles(full, model) & profiles(baseline_off, model)),
                       'same_optimal_aqt_profiles': profiles(full, model) == profiles(baseline_off, model),
                       'optimum_on': after, 'optimum_off': before})
        for row in near:
            mix = row['configuration']
            bb = count_search(case, reads, mix, model)
            optimum = row[model]['optimum']
            if not same_cost(bb['optimum'], optimum['cost']):
                raise ValueError(f'BB and EXH optima differ for {case} {reads} {model} {mix}')
            storage = optimum['components']['storage']
            write_cost = optimum['components']['write']
            early_cost = storage + FREQUENCIES[mix][1] * write_cost
            pruning.append({'configuration': mix, 'model': model, 'bb': bb,
                            'schema_reduction_percent': -percent_gap(bb['schemas'], exh['schemas']),
                            'state_reduction_percent': -percent_gap(bb['states'], exh['states']),
                            'early_cost_share': early_cost / optimum['cost'],
                            'storage_share': storage / optimum['cost']})
        if include_orders:
            normalized = full.normalized_order(model, reads)
            base = next(row['bb'] for row in pruning if row['model'] == model and row['configuration'] == 'storage')
            for order in query_orders(case, reads, full, order_sample):
                bb = base if order == reads else count_search(case, order, 'storage', model)
                if not same_cost(bb['optimum'], after['cost']):
                    raise ValueError(f'Query order changes the optimum for {case} {order} {model}')
                orders.append({'model': model, 'order': order, 'expensive_first': order == normalized, **bb})
    chen_space = baseline_off if eac else full
    for mix in FREQUENCIES:
        layout = run_chen(case, reads, mix, jar)
        key = layout_key(layout, chen_space.domain, chen_space.queries)
        chengen.append(chen_space.chengen_comparison(mix, key))

    return {'case': case, 'reads': reads, 'exh': baselines, 'near_optimal': near, 'best_assignment': ba,
            'pruning': pruning, 'query_orders': orders, 'chengen': chengen}


def check(row, reference):
    case, reads = row['case'], list(row['reads'])
    expected = next(r for r in reference if (r['case'], r['reads']) == (case, reads))
    for model, result in row['exh'].items():
        if any(result[key] != expected['exh'][model][key] for key in ('states', 'plans', 'schemas')):
            raise ValueError(f'EXH counts differ from the paper for {case} {reads} {model}')
    for run in row['pruning']:
        mix, model = run['configuration'], run['model']
        actual, baseline = run['bb'], expected['bb'][model][mix]
        if (any(actual[k] != baseline[k] for k in ('states', 'plans', 'schemas'))
                or not same_cost(actual['optimum'], baseline['optimum'])):
            raise ValueError(f'BB disagrees with the paper for {case} {reads} {model} {mix}')
    storage = next(r for r in row['near_optimal'] if r['configuration'] == 'storage')
    for model, baseline in expected['storage_cohorts'].items():
        actual = storage[model]
        if actual['near_optimal']['schemas'] != baseline['near'] or not same_cost(actual['optimum']['cost'], baseline['optimum']):
            raise ValueError(f'Near-optimal cohort differs for {case} {reads} {model}')
    for run in row['chengen']:
        mix = run['configuration']
        baseline = expected['chengen'][mix]
        if any(not same_cost(run[key], baseline[key]) for key in ('optimum', 'chengen')):
            raise ValueError(f'ChenGen costs differ from the paper for {case} {reads} {mix}')


def summarize(rows):
    pruning, timings, near, chen = (defaultdict(list) for _ in range(4))
    exh_times = defaultdict(list)
    for row in rows:
        case, size = row['case'], len(row['reads'])
        exh_times[case, size].append(row['exh']['chenmod']['seconds'])
        if case == 'eac':
            exh_times[case, size].append(row['exh']['cm2']['seconds'])
        for run in row['pruning']:
            pruning[case, size, run['configuration'], run['model']].append(run['schema_reduction_percent'])
            timings[case, size].append(run['bb']['seconds'])
        for mix in row['near_optimal']:
            for model in MODEL_NAMES:
                near[case, mix['configuration'], model].append(mix[model])
        for run in row['chengen']:
            for scope in (case, 'all'):
                chen[scope, run['configuration']].append(run['excess_percent'])

    def averages(records):
        return {key: fmean(r[key] for r in records) for key in ('collections', 'redundancy', 'read_joins')}

    def standard_deviation(values):
        return stdev(values) if len(values) > 1 else None

    order_summary = []
    for row in rows:
        for model in MODEL_NAMES:
            runs = [r for r in row['query_orders'] if r['model'] == model]
            if not runs:
                continue
            best, worst = min(runs, key=lambda r: r['states']), max(runs, key=lambda r: r['states'])
            original = next(r for r in runs if tuple(r['order']) == tuple(row['reads']))
            order_summary.append({'case': row['case'], 'reads': row['reads'], 'model': model,
                                  'best_order': best['order'], 'worst_order': worst['order'],
                                  'best_vs_worst_saving_percent': -percent_gap(best['states'], worst['states']),
                                  'best_vs_original_saving_percent': -percent_gap(best['states'], original['states']),
                                  'expensive_first_is_best': any(r['expensive_first'] and r['states'] == best['states']
                                                                 for r in runs)})

    return {
        'query_order': order_summary,
        'pruning': [
            {'case': case, 'read_queries': size, 'configuration': mix, 'model': model,
             'mean_distinct_schemas_avoided_percent': fmean(values)}
            for (case, size, mix, model), values in sorted(pruning.items())
        ],
        'generation_times': [
            {'case': case, 'read_queries': size, 'exh_mean_seconds': fmean(exh_times[case, size]),
             'exh_std_seconds': standard_deviation(exh_times[case, size]),
             'bb_mean_seconds': fmean(values), 'bb_std_seconds': standard_deviation(values),
             'speedup': fmean(exh_times[case, size]) / fmean(values)}
            for (case, size), values in sorted(timings.items())
        ],
        'near_optimal': [
            {'case': case, 'configuration': mix, 'model': model,
             **{field: averages([r[field] for r in runs]) for field in ('exhaustive', 'near_optimal')}}
            for (case, mix, model), runs in sorted(near.items())
        ],
        'chengen': [
            {'case': case, 'configuration': mix, 'workloads': len(gaps),
             'generator_cheaper': sum(gap > 1e-8 for gap in gaps),
             'chengen_cheaper': sum(gap < -1e-8 for gap in gaps),
             'average_gap_percent': fmean(gaps), 'max_gap_percent': max(gaps)}
            for (case, mix), gaps in sorted(chen.items())
        ],
    }


def main():
    parser = argparse.ArgumentParser(description='Regenerate the experimental results from the workload inputs.')
    parser.add_argument('--output', type=Path, default=ROOT / 'results')
    parser.add_argument('--jar', type=Path, default=DEFAULT_JAR)
    parser.add_argument('--case', choices=READ_IDS)
    parser.add_argument('--queries', type=query_ids, help='Run one of the paper workloads for --case')
    parser.add_argument('--skip-orders', action='store_true', help='Skip the query-order experiment')
    parser.add_argument('--resume', action='store_true', help='Reuse completed workloads in the output directory')
    args = parser.parse_args()
    if args.queries and not args.case:
        parser.error('--queries requires --case')

    reference = load(RESOURCES / 'experiments/reference.json')
    selected = [(case, reads) for case, reads in PAPER_WORKLOADS
                if (args.case is None or case == args.case)
                and (args.queries is None or reads == args.queries)]
    if not selected:
        parser.error('No paper workload matches the selection')
    if not args.jar.is_file():
        parser.error('Build the ChenGen JAR with the Gradle shadowJar task first')

    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    rows = []
    for case, reads in selected:
        path = output / f"{case}-{'-'.join(map(str, reads))}.json"
        print(f'{case} {reads}', file=sys.stderr, flush=True)
        if args.resume and path.is_file():
            row = load(path)
            if args.skip_orders or row['query_orders'] or (case == 'onlinestore' and reads not in ONLINESTORE_ORDER_SAMPLE):
                check(row, reference)
                rows.append(row)
                continue
        row = run_workload(case, reads, args.jar, not args.skip_orders, ONLINESTORE_ORDER_SAMPLE)
        check(row, reference)
        write(path, row)
        rows.append(row)
    write(output / 'summary.json', summarize(rows))
