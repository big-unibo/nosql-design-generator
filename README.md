# Cost-Based Optimization of Logical Schemas for Document-Based NoSQL Databases

*Matteo Francia, Enrico Gallinucci, Matteo Golfarelli, and Alessandra Lumini. University of Bologna, Italy. Submission to DOLAP 2027.*

This artifact contains the workload-driven generator and the ChenGen baseline for the EAC and OnlineStore experiments. The inputs describe the schema, cardinalities and workload, so a running NoSQL database is unnecessary.

## Setup

Use Python 3.11. Create and activate a virtual environment, then install the generator dependency.

```sh
python -m pip install -r requirements.txt
```

With JDK 16 or 17, build the ChenGen JAR with `bash gradlew :chen:shadowJar` on macOS/Linux or `.\gradlew.bat :chen:shadowJar` in PowerShell.

## Reproduce the experiments

After building ChenGen, start with one EAC workload or run the full 13-workload matrix. [experiments.toml](src/main/python/experiments.toml) lists the workloads in processing order, the read and write frequency multipliers, and the sample used for the query-order runs.

```sh
python src/main/python/run_experiments.py --case eac --queries 1,2,3 --skip-orders --output results/smoke
python src/main/python/run_experiments.py --output results/paper
```

Both commands run from the workload inputs, use no database, and compare the regenerated counts and costs with [reference values](src/main/resources/experiments/reference.json). The per-workload JSON includes the cost and structure of the near-optimal cohorts, the effect of BA and pruning, the query-order runs, and the ChenGen comparison. The comparison uses the least expensive admissible plan for ChenGen's layout under ChenMod, with BA off for EAC and on for OnlineStore. `summary.json` aggregates the values by case, workload size or configuration, and model as appropriate.

Each workload is saved after it passes the checks. Use `--resume` with the same output directory to reuse completed workloads. Exhaustive OnlineStore runs with five reads can take about two hours per workload, and the query-order runs add time. The timing summary measures the current machine.

## Generate solutions

Run from the repository root. Supply read query IDs in processing order. EAC accepts 1, 2, 3 and 5, with Q4 omitted as a duplicate. OnlineStore accepts 1 through 6. The workload includes the writes for every entity.

```sh
python src/main/python/run_generator.py generate eac --queries 1,2,3 --model cm2 --search bb
python src/main/python/run_generator.py generate onlinestore --queries 1,2,3,6 --configuration read --model chenmod --no-ba --search exh
```

- `--configuration storage` uses the original frequencies. `read` multiplies reads by 10⁶, and `write` multiplies writes by 10⁵.
- `--model cm2` uses the paper's Azure Cosmos DB cost parameters. `--model chenmod` uses frequency-weighted document reads and writes.
- `--ba` enables best assignment (the default). Use `--no-ba` to disable it.
- `--search bb` enables cost-bound pruning (the default). `--search exh` explores the entire workload-induced space.

Standard output is JSON Lines. Each solution includes its collections, annotated query trees, access plans and cost. The final summary identifies the best solution by position. BB emits the complete plans reached before pruning and EXH emits all complete plans.

To run ChenGen and print its proposed layout, use the same case, workload and workload configuration.

```sh
python src/main/python/run_generator.py chen eac --queries 1,2,3 --configuration write
```

ChenGen incorporates the Apache-2.0 [QueryPathGraph implementation](https://github.com/dollychan/QueryPathGraph-master) by Chen, Davoudian and Liu. See [chen/NOTICE](chen/NOTICE) and [chen/LICENSE](chen/LICENSE).

## Save to PostgreSQL

Install the optional driver with `python -m pip install -r requirements-db.txt`. Create an empty PostgreSQL database and initialize its tables before running the generator.

```sh
psql -h localhost -U postgres -d nosql_design -v ON_ERROR_STOP=1 -f src/main/sql/schema.sql
```

Copy [src/main/sql/db.example.json](src/main/sql/db.example.json) to `db.local.json` in the repository root and fill in the connection details. Git ignores `db.local.json`. Pass the path to the generator.

```sh
python src/main/python/run_generator.py generate eac --queries 1,2,3 --model cm2 --db-config db.local.json
```

The command prints the run ID. The `runs` table stores its settings and summary, and `solutions` stores the same solution records that would be printed to stdout.

## Code layout

- [run_experiments.py](src/main/python/run_experiments.py) runs the paper matrix. [run_generator.py](src/main/python/run_generator.py) runs one workload with options set on the command line.
- [workloads](src/main/python/nosql_design/workloads) defines EAC and OnlineStore. [costs](src/main/python/nosql_design/costs) contains CM², ChenMod and the CM² pricing parameters.
- [generator](src/main/python/nosql_design/generator) implements logical schema exploration. [experiments](src/main/python/nosql_design/experiments) runs the searches and aggregates the results.

## License

The artifact code is licensed under the [Apache License 2.0](LICENSE).
