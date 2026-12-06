"""Measure real Linux scheduling behavior on one logical CPU."""

from __future__ import annotations

import csv
import os
import select
import subprocess
import sys
from contextlib import ExitStack
from pathlib import Path
from time import perf_counter, sleep

from .errors import MiniOSError

IO_READS = 30
IO_INTERVAL = 0.01
TIMEOUT = 30


def _worker(kind: str) -> None:
    # Lecture 7: contrast runnable CPU work with blocking pipe reads.
    print("READY", flush=True)
    if not sys.stdin.buffer.read(1):
        return
    if kind == "cpu":
        value = 0
        for _ in range(4_000_000):
            value = (value * 33 + 1) & 0xFFFFFFFF
    else:
        for _ in range(IO_READS):
            if not sys.stdin.buffer.read(1):
                break


def _snapshot(pid: int) -> tuple[int, int, int, int]:
    proc = Path("/proc") / str(pid)
    status = dict(line.split(":", 1) for line in
                  (proc / "status").read_text().splitlines() if ":" in line)
    # The command name can contain spaces and parentheses. Field 3 follows it.
    fields = (proc / "stat").read_text().rsplit(")", 1)[1].split()
    return (int(status["voluntary_ctxt_switches"]),
            int(status["nonvoluntary_ctxt_switches"]),
            int(fields[11]), int(fields[12]))


def _capture(*command: str) -> str:
    return subprocess.check_output(command, text=True, timeout=TIMEOUT)


def _cleanup(child: subprocess.Popen) -> None:
    if child.poll() is None:
        child.kill()
    child.wait()
    child.stdin.close()
    child.stdout.close()


def _collect(children: dict, repetition: int) -> list[dict]:
    # Lecture 3: observe completion without reaping, so final /proc counters survive.
    start = perf_counter()
    for child in children:
        child.stdin.write(b"S")
        child.stdin.flush()
    pending = dict(children)
    rows = []
    sent = 0
    next_write = start + IO_INTERVAL
    ticks_per_second = os.sysconf("SC_CLK_TCK")
    while pending:
        now = perf_counter()
        if now - start >= TIMEOUT:
            raise MiniOSError("PROBE", "workers exceeded the completion timeout")
        for child, (kind, nice) in list(pending.items()):
            done = os.waitid(os.P_PID, child.pid, os.WEXITED | os.WNOHANG | os.WNOWAIT)
            if done is None:
                continue
            elapsed = perf_counter() - start
            voluntary, involuntary, user, system = _snapshot(child.pid)
            if child.wait() != 0 or (kind == "io" and sent < IO_READS):
                raise MiniOSError("PROBE", f"worker {child.pid} exited early")
            rows.append(dict(repetition=repetition, workload=kind, nice=nice,
                             pid=child.pid, voluntary_ctxt_switches=voluntary,
                             nonvoluntary_ctxt_switches=involuntary,
                             user_cpu_seconds=user / ticks_per_second,
                             system_cpu_seconds=system / ticks_per_second,
                             wall_seconds=round(elapsed, 6)))
            del pending[child]
        if sent < IO_READS and now >= next_write:
            for child, (kind, _) in pending.items():
                if kind == "io":
                    child.stdin.write(b"I")
                    child.stdin.flush()
            sent += 1
            next_write = now + IO_INTERVAL
        if pending:
            sleep(0.002)
    return sorted(rows, key=lambda row: (row["workload"], row["nice"]))


def _run_once(repetition: int) -> tuple[list[dict], str]:
    # Lecture 4: launch child processes and verify their affinity and priority.
    with ExitStack() as cleanup:
        children = {}
        for kind in ("cpu", "io"):
            for nice in (0, 5, 10):
                child = subprocess.Popen(
                    ["taskset", "-c", "0", "nice", "-n", str(nice),
                     sys.executable, "-m", "minios.probe", kind],
                    stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                )
                cleanup.callback(_cleanup, child)
                children[child] = kind, nice
        for child, (_, nice) in children.items():
            if not select.select([child.stdout], [], [], TIMEOUT)[0]:
                raise MiniOSError("PROBE", f"worker {child.pid} did not become ready")
            if child.stdout.readline() != b"READY\n":
                raise MiniOSError("PROBE", f"worker {child.pid} failed to start")
            if os.sched_getaffinity(child.pid) != {0} or os.getpriority(os.PRIO_PROCESS, child.pid) != nice:
                raise MiniOSError("PROBE", f"worker {child.pid} has unexpected affinity or nice")
        system = (f"Repetition {repetition}\n\n$ ps -eo pid,ni,pri,stat,comm\n"
                  + _capture("ps", "-eo", "pid,ni,pri,stat,comm")
                  + "\n$ pstree -p\n" + _capture("pstree", "-p"))
        return _collect(children, repetition), system


def run_probe(results: Path = Path("results")) -> str:
    """Record five experiments and return a per-child summary table."""
    # Lecture 7: collect comparable measurements across repeated trials.
    if sys.platform != "linux":
        raise MiniOSError("PROBE", "run the probe under Linux")
    if 0 not in os.sched_getaffinity(0):
        raise MiniOSError("PROBE", "CPU 0 is unavailable to this process")
    rows = []
    try:
        system = ["$ uname -r\n" + _capture("uname", "-r")]
        for repetition in range(1, 6):
            measured, snapshot = _run_once(repetition)
            rows.extend(measured)
            system.append(snapshot)
        results.mkdir(parents=True, exist_ok=True)
        with (results / "probe.csv").open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
        (results / "system.txt").write_text("\n".join(system), encoding="utf-8")
    except (OSError, ValueError, KeyError, IndexError, subprocess.SubprocessError) as exc:
        raise MiniOSError("PROBE", str(exc)) from exc
    lines = ["RUN TYPE NICE PID     VOL  INVOL  USER(s)   SYS(s)  WALL(s)"]
    for row in rows:
        lines.append(
            "{repetition:>3} {workload:>4} {nice:>4} {pid:>6} "
            "{voluntary_ctxt_switches:>6} {nonvoluntary_ctxt_switches:>6} "
            "{user_cpu_seconds:>8.3f} {system_cpu_seconds:>8.3f} {wall_seconds:>8.3f}".format(**row)
        )
    return "\n".join(lines)


if __name__ == "__main__":
    _worker(sys.argv[1])
