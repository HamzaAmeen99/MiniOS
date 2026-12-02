"""Tests for all Phase 2 scheduling policies and output metrics."""

from __future__ import annotations

import pytest

from minios.errors import MiniOSError
from minios.pcb import ProcessTable
from minios.scheduler import animation_frames, format_result, schedule


def sample_table() -> ProcessTable:
    table = ProcessTable()
    table.load_csv("workloads/sample.csv")
    return table


@pytest.mark.parametrize(
    ("algorithm", "quantum", "averages", "switches"),
    [
        ("fcfs", None, (5.75, 11.25, 5.75), 3),
        ("sjf", None, (5.25, 10.75, 5.25), 3),
        ("srtf", None, (5.00, 10.50, 4.25), 4),
        ("rr", 4, (9.25, 14.75, 4.00), 6),
    ],
)
def test_assignment_self_checks(
    algorithm: str,
    quantum: int | None,
    averages: tuple[float, float, float],
    switches: int,
) -> None:
    result = schedule(sample_table().processes, algorithm, quantum)
    actual = (
        result.average_waiting,
        result.average_turnaround,
        result.average_response,
    )
    assert actual == averages
    assert result.context_switches == switches


def test_fcfs_exact_gantt_and_summary() -> None:
    result = schedule(sample_table().processes, "fcfs")
    output = format_result(result)
    assert output.startswith("GANTT: [0-P1-5] [5-P2-8] [8-P3-16] [16-P4-22]")
    assert "AVG_WT=5.75 AVG_TAT=11.25 AVG_RT=5.75" in output
    assert "CPU_UTIL=100.00% THROUGHPUT=0.18 SWITCHES=3" in output


def test_priority_is_nonpreemptive_and_lower_number_wins() -> None:
    result = schedule(sample_table().processes, "priority")
    assert [segment.label for segment in result.segments] == ["P1", "P2", "P4", "P3"]


def test_idle_interval_reduces_utilization() -> None:
    table = ProcessTable()
    table.spawn("P1", 3, 2, 1)
    result = schedule(table.processes, "fcfs")
    assert [(item.start, item.label, item.end) for item in result.segments] == [
        (0, "IDLE", 3),
        (3, "P1", 5),
    ]
    assert result.cpu_utilization == 40.0
    assert result.context_switches == 0


def test_sjf_ties_use_arrival_then_pid() -> None:
    table = ProcessTable()
    table.spawn("late", 1, 2, 0, pid=1)
    table.spawn("early-high-pid", 0, 2, 0, pid=9)
    table.spawn("early-low-pid", 0, 2, 0, pid=3)
    result = schedule(table.processes, "sjf")
    assert [segment.pid for segment in result.segments] == [3, 9, 1]


def test_rr_admits_arrival_before_preempted_process() -> None:
    table = ProcessTable()
    table.spawn("P1", 0, 4, 0)
    table.spawn("P2", 2, 1, 0)
    result = schedule(table.processes, "rr", 2)
    assert [segment.label for segment in result.segments] == ["P1", "P2", "P1"]


def test_scheduler_does_not_mutate_pcbs() -> None:
    table = sample_table()
    schedule(table.processes, "srtf")
    schedule(table.processes, "rr", 4)
    assert all(pcb.remaining == pcb.burst for pcb in table.processes)
    assert all(pcb.first_run is None and pcb.finish is None for pcb in table.processes)


@pytest.mark.parametrize("quantum", [0, -1])
def test_rr_rejects_nonpositive_quantum(quantum: int) -> None:
    with pytest.raises(MiniOSError) as error:
        schedule(sample_table().processes, "rr", quantum)
    assert error.value.code == "VALUE"


def test_scheduler_rejects_empty_table_and_unknown_algorithm() -> None:
    with pytest.raises(MiniOSError, match="no runnable"):
        schedule([], "fcfs")
    with pytest.raises(MiniOSError) as error:
        schedule(sample_table().processes, "lottery")
    assert error.value.code == "ALGO"


def test_animation_frames_are_cumulative_without_delays() -> None:
    result = schedule(sample_table().processes, "fcfs")
    frames = animation_frames(result)
    assert frames[0] == "ANIMATE: [0-P1-5]"
    assert frames[-1].endswith("[16-P4-22]")
    assert len(frames) == len(result.segments)
