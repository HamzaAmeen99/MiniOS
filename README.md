# MiniOS Lab

MiniOS provides an interactive shell, process table, and tick-driven CPU scheduling.

## Requirements

- Ubuntu 22.04 or 24.04
- Python 3.10 or newer
- Git
- pytest (for the test suite)

The core application uses only the Python standard library.

## Run

From the repository root:

```bash
python3 -m minios
```

Run commands from a text file:

```bash
python3 -m minios --script commands.txt
```

Set a reproducible random seed for later simulation modules:

```bash
python3 -m minios --seed 42
```

## Commands

| Command | Description |
|---|---|
| `help` | Print the available commands |
| `load <file>` | Replace the process table from a CSV workload |
| `ps` | Print all process control blocks |
| `spawn <name> <arrival> <burst> <priority>` | Create a process |
| `kill <pid>` | Terminate a process |
| `sched <algo> [quantum]` | Run FCFS, SJF, SRTF, RR, or Priority |
| `sched <algo> [quantum] --animate` | Print the Gantt chart as cumulative frames |
| `reset` | Clear processes and the transition log |
| `log` | Print the state-transition log |
| `exit` | Leave MiniOS |

Blank lines and lines beginning with `#` are ignored in script files. Quoted
arguments are supported. A bad command prints `ERR <code>: <message>` and does
not terminate the shell.

## Workload CSV

The header is required and must be exactly:

```text
pid,name,arrival,burst,priority
```

See `workloads/sample.csv` for an example.

## Tests

```bash
python3 -m pytest -q
```

## Scheduling

The supported algorithms are `fcfs`, `sjf`, `srtf`, `rr`, and `priority`.
SJF and Priority are non-preemptive. Lower priority numbers run first. Round
Robin requires a positive integer quantum, for example:

```text
load workloads/sample.csv
sched fcfs
sched rr 4
```

The scheduler is a deterministic integer-tick simulation and does not call
`time.sleep`. Scheduling results do not mutate the loaded process table, so
multiple algorithms can be compared after one `load` command.

## Synchronization and Banker’s algorithm

```text
sync bounded-buffer 4 1
sync race
sync philosophers 5 1
bankers workloads/bankers.txt
request P1 1 0 2
```

Banker process identifiers start at P0. Reset clears the loaded Banker state.

## Experiments and draft report

Run these commands from the repository root on Ubuntu 24.04 with Python,
pandas, matplotlib, `taskset`, `nice`, `ps`, and `pstree` available.

```bash
python3 -m minios probe
python3 -m minios bench --seed 0
python3 analysis.py
python3 build_report.py
```

The probe requires access to logical CPU 0. Place the instructor's hidden
workload at `workloads/secret.csv` before rerunning the benchmark. Fill in
the change requests and obtain each team member's contribution signature
before submitting the report.
