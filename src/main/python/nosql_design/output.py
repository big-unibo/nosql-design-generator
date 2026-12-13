from contextlib import contextmanager
import json
import sys
import uuid

from .generator.search import schema_key
from .serialization import make_json_safe


def json_text(value):
    return json.dumps(value, allow_nan=False, separators=(',', ':'))


def print_json(value):
    print(json_text(value))


@contextmanager
def output_run(parameters, db_config):
    if db_config is None:
        print_json({'type': 'run', **parameters})
        stdout = sys.stdout
        yield lambda value: print(json_text(value), file=stdout), lambda stats: print_json({'type': 'summary', **stats})
        return
    try:
        import psycopg2
        from psycopg2.extras import Json
    except ImportError as error:
        raise ValueError('Install requirements-db.txt for PostgreSQL output') from error
    config = json.loads(db_config.read_text(encoding='utf-8-sig'))
    if not isinstance(config, dict):
        raise ValueError('The database configuration must be a JSON object')
    run_id = str(uuid.uuid4())
    with _connection_run(psycopg2, config, run_id, parameters, Json) as sink:
        yield sink


@contextmanager
def _connection_run(driver, config, run_id, parameters, adapt_json):
    from contextlib import closing
    from psycopg2.extras import execute_values

    with closing(driver.connect(**config)) as connection, connection, connection.cursor() as cursor:
        cursor.execute('INSERT INTO runs (id, parameters) VALUES (%s, %s)',
                       (run_id, adapt_json(parameters, dumps=json_text)))
        batch = []

        def flush():
            if batch:
                execute_values(cursor, 'INSERT INTO solutions (run_id, position, payload) VALUES %s', batch)
                batch.clear()

        def emit(record):
            batch.append((run_id, record['position'], adapt_json(record, dumps=json_text)))
            if len(batch) == 500:
                flush()

        def finish(stats):
            flush()
            cursor.execute('UPDATE runs SET statistics = %s WHERE id = %s',
                           (adapt_json(stats, dumps=json_text), run_id))

        yield emit, finish
    print_json({'type': 'saved', 'run_id': run_id})


class Output:
    def __init__(self, domain, emit):
        self.domain = domain
        self.emit = emit
        self.count = 0
        self.best_position = None
        self.best = float('inf')
        self.schemas = set()

    def add_solution(self, solution):
        self.count += 1
        self.schemas.add(schema_key(solution))
        if solution['costs']['total_cost'] < self.best:
            self.best = solution['costs']['total_cost']
            self.best_position = self.count
        data = {
            'collections': solution['cms'],
            'annotated_queries': {name: query['tree'] for name, query in solution['query_combo'].items()},
            'access_plans': solution['qps'],
            'costs': solution['costs'],
        }
        self.emit({'type': 'solution', 'position': self.count, **make_json_safe(data, self.domain)})
