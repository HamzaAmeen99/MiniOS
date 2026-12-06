"""Tests for PCB and process-table behavior."""

from __future__ import annotations

from pathlib import Path

import pytest

from minios.errors import MiniOSError
from minios.pcb import ProcessState, ProcessTable


@pytest.mark.parametrize("row", ['1,P1,0,3,2,extra', '1,"unclosed,0,3,2'])
def test_load_rejects_malformed_csv_without_replacing_table(tmp_path, row):
    path = tmp_path / "bad.csv"
    path.write_text(f"pid,name,arrival,burst,priority\n{row}\n", encoding="utf-8")
    table = ProcessTable()
    table.spawn("original", 0, 1, 0)
    with pytest.raises(MiniOSError, match="ERR CSV:"):
        table.load_csv(path)
    assert table.processes[0].name == "original"


def test_spawn_builds_complete_pcb_and_log() -> None:
    table = ProcessTable()
    pcb = table.spawn("worker", 2, 7, 1)
    assert (pcb.pid, pcb.state, pcb.remaining) == (1, ProcessState.NEW, 7)
    assert (pcb.first_run, pcb.finish) == (None, None)
    assert table.transitions[0].reason == "created"


def test_spawn_allocates_after_explicit_pid() -> None:
    table = ProcessTable()
    table.spawn("loaded", 0, 1, 0, pid=8)
    assert table.spawn("next", 0, 1, 0).pid == 9


@pytest.mark.parametrize(
    ("arrival", "burst", "priority", "message"),
    [(-1, 1, 0, "arrival"), (0, 0, 0, "burst"), (0, 1, -1, "priority")],
)
def test_spawn_rejects_invalid_values(
    arrival: int, burst: int, priority: int, message: str
) -> None:
    with pytest.raises(MiniOSError, match=message):
        ProcessTable().spawn("P", arrival, burst, priority)


def test_kill_terminates_process_and_records_transition() -> None:
    table = ProcessTable()
    pcb = table.spawn("P1", 0, 5, 2)
    table.kill(pcb.pid)
    assert (pcb.state, pcb.remaining) == (ProcessState.TERMINATED, 0)
    assert table.transitions[-1].reason == "killed"


def test_second_kill_is_rejected() -> None:
    table = ProcessTable()
    table.spawn("P1", 0, 1, 1)
    table.kill(1)
    with pytest.raises(MiniOSError) as error:
        table.kill(1)
    assert error.value.code == "STATE"


def test_reset_clears_table_log_and_pid_counter() -> None:
    table = ProcessTable()
    table.spawn("P1", 0, 1, 1)
    table.reset()
    assert table.processes == ()
    assert table.transitions == ()
    assert table.spawn("P2", 0, 1, 1).pid == 1


def test_load_sample_workload() -> None:
    table = ProcessTable()
    count = table.load_csv(Path("workloads/sample.csv"))
    assert count == 4
    assert [pcb.pid for pcb in table.processes] == [1, 2, 3, 4]
    assert table.get(3).burst == 8


def test_invalid_csv_does_not_replace_existing_table(tmp_path: Path) -> None:
    table = ProcessTable()
    table.spawn("original", 0, 1, 1)
    bad_csv = tmp_path / "bad.csv"
    bad_csv.write_text("pid,name,arrival,burst,priority\n1,P1,no,5,2\n", encoding="utf-8")
    with pytest.raises(MiniOSError) as error:
        table.load_csv(bad_csv)
    assert error.value.code == "CSV"
    assert table.get(1).name == "original"


def test_load_rejects_wrong_header(tmp_path: Path) -> None:
    bad_csv = tmp_path / "bad.csv"
    bad_csv.write_text("pid,name,burst\n1,P1,5\n", encoding="utf-8")
    with pytest.raises(MiniOSError, match="header"):
        ProcessTable().load_csv(bad_csv)


def test_load_rejects_missing_name_as_csv_error(tmp_path: Path) -> None:
    bad_csv = tmp_path / "bad.csv"
    bad_csv.write_text("pid,name,arrival,burst,priority\n1\n", encoding="utf-8")
    with pytest.raises(MiniOSError) as error:
        ProcessTable().load_csv(bad_csv)
    assert error.value.code == "CSV"
