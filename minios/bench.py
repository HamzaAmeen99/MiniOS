"""Generate workloads and compare MiniOS scheduling policies."""

import csv
import random
from pathlib import Path

from .pcb import ProcessTable
from .scheduler import schedule

WORKLOADS = ("cpu-heavy", "interactive", "mixed")
POLICIES = tuple((name, None) for name in ("fcfs", "sjf", "srtf", "priority")) + tuple(
    ("rr", quantum) for quantum in (1, 2, 4, 8, 16)
)
COLUMNS = ("workload", "seed", "algo", "quantum", "avg_wt", "avg_tat",
           "avg_rt", "cpu_util", "throughput", "switches")


def make_workload(workload: str, seed: int) -> ProcessTable:
    # Lecture 7: vary service demand while sharing each workload across policies.
    rng = random.Random(seed)
    long_jobs = set(rng.sample(range(50), 10)) if workload == "mixed" else set()
    table = ProcessTable()
    for index in range(50):
        if workload == "cpu-heavy":
            arrival, burst = rng.randrange(100), rng.randint(15, 40)
        elif workload == "interactive":
            arrival, burst = rng.randrange(150), rng.randint(1, 5)
        else:
            arrival = (index // 10) * 30 + rng.randrange(8)
            burst = rng.randint(15, 40) if index in long_jobs else rng.randint(1, 5)
        table.spawn(f"P{index + 1}", arrival, burst, rng.randint(0, 4))
    return table


def _measure(table: ProcessTable, workload: str, seed: int | None):
    for algorithm, quantum in POLICIES:
        result = schedule(table.processes, algorithm, quantum)
        yield ((workload, seed, algorithm, quantum, result.average_waiting,
                result.average_turnaround, result.average_response,
                result.cpu_utilization, result.throughput, result.context_switches),
               max(process.waiting for process in result.metrics))


def _write_csv(path: Path, columns, rows) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(columns)
        writer.writerows(rows)


def run_bench(seed: int = 0, output: Path = Path("results")) -> str:
    # Lecture 7: repeat the policy comparison across independent seeded workloads.
    rows, fairness = [], []
    for workload in WORKLOADS:
        for run_seed in range(seed, seed + 10):
            for row, maximum in _measure(make_workload(workload, run_seed), workload, run_seed):
                rows.append(row)
                fairness.append((*row[:4], maximum))
    output.mkdir(parents=True, exist_ok=True)
    _write_csv(output / "bench.csv", COLUMNS, rows)
    _write_csv(output / "fairness.csv", (*COLUMNS[:4], "max_wt"), fairness)
    message = f"BENCH rows={len(rows)} seeds={seed}..{seed + 9}"
    secret = Path("workloads/secret.csv")
    if secret.is_file():
        table = ProcessTable()
        table.load_csv(secret)
        _write_csv(output / "secret_results.csv", COLUMNS,
                   (row for row, _ in _measure(table, "secret", None)))
        message += " secret=results/secret_results.csv"
    return message


def starvation_wait(high_jobs: int) -> int:
    """Show how a stream of higher-priority arrivals delays a ready job."""
    table = ProcessTable()
    low = table.spawn("low", 0, 1, 5)
    for arrival in range(high_jobs):
        table.spawn(f"high-{arrival}", arrival, 1, 0)
    result = schedule(table.processes, "priority")
    return next(metric.waiting for metric in result.metrics if metric.pid == low.pid)
