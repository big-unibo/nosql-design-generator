from decimal import Decimal
import json
from pathlib import Path
import re
import subprocess
import tempfile

from .config import FREQUENCIES, RESOURCES, ROOT
from .workloads.prepare import validate_reads

DEFAULT_JAR = ROOT / 'chen/build/libs/chengen.jar'


def run_chen(case, reads, configuration, jar=DEFAULT_JAR):
    reads = validate_reads(case, reads)
    if not jar.is_file():
        raise ValueError(f'ChenGen JAR not found at {jar}. Run the Gradle shadowJar task first.')
    source = (RESOURCES / f'workloads/chen-{case}.info').read_text(encoding='utf-8')
    header, *pairs = re.split(r'^--Q(\d+)\s*\n', source, flags=re.MULTILINE)
    queries = dict(zip(map(int, pairs[::2]), pairs[1::2]))
    read_scale, write_scale = FREQUENCIES[configuration]
    # The parser expects plain decimal frequencies at the end of each declaration.
    header = re.sub(r'^(\}\s*)([\d.]+)\s*$', lambda m: m[1] + format(Decimal(m[2]) * write_scale, 'f'),
                    header, flags=re.MULTILINE)
    text = header + '\n'
    for number in sorted(reads):
        query = re.sub(r'(;\s*)([\d.]+)\s*$', lambda m: m[1] + format(Decimal(m[2]) * read_scale, 'f'),
                       queries[number])
        text += f'--Q{number}\n{query}\n'
    with tempfile.TemporaryDirectory() as directory:
        input_file = Path(directory) / 'workload.info'
        schema_file = Path(directory) / 'schema.json'
        input_file.write_text(text, encoding='utf-8')
        process = subprocess.run(
            ['java', '-jar', str(jar.resolve()), str(input_file), str(schema_file), case],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding='utf-8', errors='replace',
        )
        if process.returncode:
            raise ValueError(f'ChenGen failed for {case} {reads} ({configuration}):\n{process.stdout}')
        return json.loads(schema_file.read_text(encoding='utf-8'))
