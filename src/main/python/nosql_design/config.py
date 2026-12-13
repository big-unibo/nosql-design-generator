from pathlib import Path
import tomllib

PYTHON_ROOT = Path(__file__).resolve().parents[1]
ROOT = PYTHON_ROOT.parents[2]
RESOURCES = PYTHON_ROOT.parent / 'resources'

with (PYTHON_ROOT / 'experiments.toml').open('rb') as stream:
    settings = tomllib.load(stream)

FREQUENCIES = {name: tuple(scales) for name, scales in settings['frequency_multipliers'].items()}
PAPER_WORKLOADS = tuple(
    (case, tuple(reads))
    for case, workloads in settings['workloads'].items()
    for reads in workloads
)
ONLINESTORE_ORDER_SAMPLE = {tuple(reads) for reads in settings['query_order']['onlinestore']}
