"""Tick-driven CPU scheduling algorithms and result formatting."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Sequence

from .errors import MiniOSError
from .pcb import PCB, ProcessState


@dataclass(frozen=True, slots=True)
class GanttSegment:
    """One contiguous CPU or idle interval."""

    start: int
    end: int
    pid: int | None
    label: str


@dataclass(frozen=True, slots=True)
class ProcessMetrics:
    """Completion metrics for one process."""

    pid: int
    label: str
    completion: int
    turnaround: int
    waiting: int
    response: int


@dataclass(frozen=True, slots=True)
class ScheduleResult:
    """Complete output of one scheduling simulation."""

    algorithm: str
    quantum: int | None
    segments: tuple[GanttSegment, ...]
    metrics: tuple[ProcessMetrics, ...]
    average_waiting: float
    average_turnaround: float
    average_response: float
    cpu_utilization: float
    throughput: float
    context_switches: int


@dataclass(slots=True)
class _RuntimeProcess:
    pid: int
    label: str
    arrival: int
    burst: int
    priority: int
    remaining: int
    first_run: int | None = None
    finish: int | None = None


class _Timeline:
    """Coalesce tick events into compact Gantt intervals."""

    def __init__(self) -> None:
        self.segments: list[GanttSegment] = []

    def add_tick(self, time: int, process: _RuntimeProcess | None) -> None:
        pid = None if process is None else process.pid
        label = "IDLE" if process is None else process.label
        if self.segments and self.segments[-1].pid == pid and self.segments[-1].end == time:
            previous = self.segments[-1]
            self.segments[-1] = GanttSegment(previous.start, time + 1, pid, label)
            return
        self.segments.append(GanttSegment(time, time + 1, pid, label))


def schedule(
    pcbs: Iterable[PCB],
    algorithm: str,
    quantum: int | None = None,
) -> ScheduleResult:
    """Run one scheduling policy without mutating the supplied PCBs."""
    # Lecture 7 scheduling concept: simulate dispatch and execution in integer ticks.
    normalized = algorithm.lower()
    allowed = {"fcfs", "sjf", "srtf", "rr", "priority"}
    if normalized not in allowed:
        raise MiniOSError("ALGO", f"unknown scheduling algorithm '{algorithm}'")
    if normalized == "rr":
        if quantum is None:
            raise MiniOSError("ARG", "rr requires a quantum")
        if quantum <= 0:
            raise MiniOSError("VALUE", "quantum must be greater than 0")
    elif quantum is not None:
        raise MiniOSError("ARG", f"{normalized} does not accept a quantum")

    processes = [
        _RuntimeProcess(
            pcb.pid, pcb.name, pcb.arrival, pcb.burst, pcb.priority, pcb.burst
        )
        for pcb in pcbs
        if pcb.state is not ProcessState.TERMINATED
    ]
    if not processes:
        raise MiniOSError("STATE", "no runnable processes loaded")

    if normalized == "rr":
        timeline = _run_round_robin(processes, quantum)
    elif normalized == "srtf":
        timeline = _run_srtf(processes)
    else:
        timeline = _run_nonpreemptive(processes, normalized)
    return _build_result(normalized, quantum, processes, timeline.segments)


def _run_nonpreemptive(
    processes: list[_RuntimeProcess], algorithm: str
) -> _Timeline:
    """Run FCFS, SJF, or non-preemptive Priority."""
    # Lecture 7 scheduling concept: the selected process holds the CPU to completion.
    timeline = _Timeline()
    time = 0
    unfinished = len(processes)
    while unfinished:
        ready = [item for item in processes if item.arrival <= time and item.remaining > 0]
        if not ready:
            timeline.add_tick(time, None)
            time += 1
            continue
        if algorithm == "fcfs":
            current = min(ready, key=lambda item: (item.arrival, item.pid))
        elif algorithm == "sjf":
            current = min(ready, key=lambda item: (item.burst, item.arrival, item.pid))
        else:
            current = min(ready, key=lambda item: (item.priority, item.arrival, item.pid))
        current.first_run = time
        while current.remaining:
            timeline.add_tick(time, current)
            current.remaining -= 1
            time += 1
        current.finish = time
        unfinished -= 1
    return timeline


def _run_srtf(processes: list[_RuntimeProcess]) -> _Timeline:
    """Run preemptive shortest-remaining-time-first one tick at a time."""
    # Lecture 7 scheduling concept: reconsider the shortest remaining job every tick.
    timeline = _Timeline()
    time = 0
    unfinished = len(processes)
    while unfinished:
        ready = [item for item in processes if item.arrival <= time and item.remaining > 0]
        if not ready:
            timeline.add_tick(time, None)
            time += 1
            continue
        current = min(ready, key=lambda item: (item.remaining, item.arrival, item.pid))
        if current.first_run is None:
            current.first_run = time
        timeline.add_tick(time, current)
        current.remaining -= 1
        time += 1
        if current.remaining == 0:
            current.finish = time
            unfinished -= 1
    return timeline


def _run_round_robin(processes: list[_RuntimeProcess], quantum: int) -> _Timeline:
    """Run Round Robin with arrivals queued before an expired process."""
    # Lecture 7 scheduling concept: rotate ready processes after a fixed time quantum.
    timeline = _Timeline()
    pending = sorted(processes, key=lambda item: (item.arrival, item.pid))
    ready: list[_RuntimeProcess] = []
    time = 0
    next_arrival = 0

    def admit() -> None:
        nonlocal next_arrival
        while next_arrival < len(pending) and pending[next_arrival].arrival <= time:
            ready.append(pending[next_arrival])
            next_arrival += 1

    while next_arrival < len(pending) or ready:
        admit()
        if not ready:
            timeline.add_tick(time, None)
            time += 1
            continue
        current = ready.pop(0)
        if current.first_run is None:
            current.first_run = time
        used = 0
        while used < quantum and current.remaining > 0:
            timeline.add_tick(time, current)
            current.remaining -= 1
            used += 1
            time += 1
            admit()
        if current.remaining == 0:
            current.finish = time
        else:
            ready.append(current)
    return timeline


def _build_result(
    algorithm: str,
    quantum: int | None,
    processes: list[_RuntimeProcess],
    segments: list[GanttSegment],
) -> ScheduleResult:
    # Lecture 7 metrics: derive CT, TAT, WT, RT, utilization, and throughput.
    ordered = sorted(processes, key=lambda item: item.pid)
    metrics = tuple(
        ProcessMetrics(
            pid=item.pid,
            label=item.label,
            completion=_required(item.finish),
            turnaround=_required(item.finish) - item.arrival,
            waiting=_required(item.finish) - item.arrival - item.burst,
            response=_required(item.first_run) - item.arrival,
        )
        for item in ordered
    )
    count = len(metrics)
    finish_time = max(item.completion for item in metrics)
    busy_time = sum(item.burst for item in processes)
    return ScheduleResult(
        algorithm=algorithm,
        quantum=quantum,
        segments=tuple(segments),
        metrics=metrics,
        average_waiting=sum(item.waiting for item in metrics) / count,
        average_turnaround=sum(item.turnaround for item in metrics) / count,
        average_response=sum(item.response for item in metrics) / count,
        cpu_utilization=(busy_time / finish_time) * 100,
        throughput=count / finish_time,
        context_switches=_count_switches(segments),
    )


def _required(value: int | None) -> int:
    if value is None:
        raise RuntimeError("scheduler did not complete a process")
    return value


def _count_switches(segments: Sequence[GanttSegment]) -> int:
    switches = 0
    previous_pid: int | None = None
    for segment in segments:
        if segment.pid is None:
            previous_pid = None
        elif previous_pid is not None and segment.pid != previous_pid:
            switches += 1
        if segment.pid is not None:
            previous_pid = segment.pid
    return switches


def format_gantt(segments: Sequence[GanttSegment]) -> str:
    """Format intervals using the exact Gantt notation from the brief."""
    return " ".join(
        f"[{segment.start}-{segment.label}-{segment.end}]" for segment in segments
    )


def format_result(result: ScheduleResult) -> str:
    """Format a complete scheduling result for the command shell."""
    # Lecture 7 analysis concept: present the timeline and comparable policy metrics.
    lines = [f"GANTT: {format_gantt(result.segments)}", "PID  CT   TAT  WT   RT"]
    for item in result.metrics:
        lines.append(
            f"{item.label:<5}{item.completion:<5}{item.turnaround:<5}"
            f"{item.waiting:<5}{item.response}"
        )
    lines.append(
        f"AVG_WT={result.average_waiting:.2f} "
        f"AVG_TAT={result.average_turnaround:.2f} "
        f"AVG_RT={result.average_response:.2f} "
        f"CPU_UTIL={result.cpu_utilization:.2f}% "
        f"THROUGHPUT={result.throughput:.2f} "
        f"SWITCHES={result.context_switches}"
    )
    return "\n".join(lines)


def animation_frames(result: ScheduleResult) -> tuple[str, ...]:
    """Return cumulative frames without delaying or changing the simulation."""
    return tuple(
        f"ANIMATE: {format_gantt(result.segments[:index])}"
        for index in range(1, len(result.segments) + 1)
    )
