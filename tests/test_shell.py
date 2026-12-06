"""Tests for interactive command dispatch and script mode."""

from __future__ import annotations

import io
from pathlib import Path

from minios.__main__ import main
from minios.shell import MiniOSShell


def make_shell() -> tuple[MiniOSShell, io.StringIO]:
    output = io.StringIO()
    return MiniOSShell(output=output), output


def test_unknown_command_prints_error_and_continues() -> None:
    shell, output = make_shell()
    assert shell.execute("does-not-exist") is True
    assert output.getvalue() == "ERR CMD: unknown command 'does-not-exist'\n"


def test_bad_arguments_do_not_crash_shell() -> None:
    shell, output = make_shell()
    shell.execute("spawn only-a-name")
    shell.execute("spawn P1 now 5 2")
    shell.execute("help")
    assert "ERR ARG:" in output.getvalue()
    assert "ERR VALUE:" in output.getvalue()
    assert "COMMANDS:" in output.getvalue()


def test_spawn_ps_kill_and_log_flow() -> None:
    shell, output = make_shell()
    for command in ("spawn P1 0 5 2", "ps", "kill 1", "log"):
        shell.execute(command)
    text = output.getvalue()
    assert "PID=1" in text
    assert "P1" in text and "NEW" in text
    assert "KILLED=1" in text
    assert "TERMINATED" in text and "killed" in text


def test_reset_restores_empty_ps_table() -> None:
    shell, output = make_shell()
    shell.execute("spawn P1 0 5 2")
    shell.execute("reset")
    shell.execute("ps")
    assert "RESET" in output.getvalue()
    assert len(shell.table.processes) == 0


def test_quoted_process_name_is_supported() -> None:
    shell, _ = make_shell()
    shell.execute('spawn "data worker" 0 3 1')
    assert shell.table.get(1).name == "data worker"


def test_exit_stops_shell() -> None:
    shell, _ = make_shell()
    assert shell.execute("exit") is False


def test_script_mode_runs_commands(tmp_path: Path, monkeypatch) -> None:
    script = tmp_path / "commands.txt"
    script.write_text("# demo\nspawn P1 0 5 2\nps\nexit\nspawn P2 0 1 1\n", encoding="utf-8")
    output = io.StringIO()
    monkeypatch.setattr("sys.stdout", output)
    assert main(["--script", str(script), "--seed", "42"]) == 0
    assert "PID=1" in output.getvalue()
    assert "P1" in output.getvalue()
    assert "P2" not in output.getvalue()


def test_missing_script_returns_error(tmp_path: Path, monkeypatch) -> None:
    output = io.StringIO()
    monkeypatch.setattr("sys.stdout", output)
    result = main(["--script", str(tmp_path / "missing.txt")])
    assert result == 1
    assert output.getvalue().startswith("ERR FILE:")


def test_interactive_stream_prints_prompt_and_survives_error() -> None:
    shell, output = make_shell()
    stream = io.StringIO("bad\nhelp\nexit\n")
    assert shell.run_interactive(stream) == 0
    assert output.getvalue().count("minios> ") == 3
    assert "ERR CMD:" in output.getvalue()
    assert "COMMANDS:" in output.getvalue()


def test_sched_command_prints_exact_metrics() -> None:
    shell, output = make_shell()
    shell.execute("load workloads/sample.csv")
    shell.execute("sched rr 4")
    text = output.getvalue()
    assert "GANTT:" in text
    assert "AVG_WT=9.25 AVG_TAT=14.75 AVG_RT=4.00" in text
    assert "SWITCHES=6" in text


def test_sched_errors_return_to_shell() -> None:
    shell, output = make_shell()
    shell.execute("sched fcfs")
    shell.execute("load workloads/sample.csv")
    shell.execute("sched rr")
    shell.execute("sched nope")
    shell.execute("help")
    text = output.getvalue()
    assert "ERR STATE:" in text
    assert "ERR ARG:" in text
    assert "ERR ALGO:" in text
    assert "COMMANDS:" in text


def test_banker_and_request_commands() -> None:
    shell, output = make_shell()
    shell.execute("bankers workloads/bankers.txt")
    shell.execute("request P1 1 0 2")
    text = output.getvalue()
    assert "NEED:" in text
    assert "SAFE: <" in text
    assert text.endswith("GRANTED\n")


def test_request_requires_loaded_banker_state() -> None:
    shell, output = make_shell()
    shell.execute("request P0 1")
    assert output.getvalue().startswith("ERR STATE:")


def test_reset_clears_banker_state() -> None:
    shell, output = make_shell()
    shell.execute("bankers workloads/bankers.txt")
    shell.execute("reset")
    shell.execute("request P0 0 0 0")
    assert output.getvalue().endswith("ERR STATE: run bankers <file> first\n")


def test_nonfinite_sync_duration_returns_to_shell() -> None:
    shell, output = make_shell()
    for duration in ("nan", "inf", "-inf"):
        assert shell.execute(f"sync bounded-buffer 2 {duration}")
    shell.execute("help")
    assert output.getvalue().count("ERR VALUE: seconds must be finite") == 3
    assert "COMMANDS:" in output.getvalue()


def test_short_synchronization_commands_return_summaries() -> None:
    shell, output = make_shell()
    shell.execute("sync bounded-buffer 2 0.03")
    shell.execute("sync philosophers 5 0.05")
    text = output.getvalue()
    assert "SYNC bounded-buffer" in text
    assert "SYNC philosophers" in text
    assert "all_ate=True" in text

def test_memory_commands_and_translation_examples() -> None:
    shell, output = make_shell()
    for command in (
        "mem init 64",
        "malloc 1 16 first",
        "mem",
        "free 1",
        "pagesize 4096",
        "pagetable 1 5 2 7 1",
        "translate 1 9000",
        "translate 1 16400",
    ):
        shell.execute(command)
    text = output.getvalue()
    assert "ALLOCATED PID=1 START=0 SIZE=16KB POLICY=first" in text
    assert "FREED PID=1 SIZE=16KB" in text
    assert "PAGE=2 OFFSET=808 FRAME=7 PHYSICAL=29480" in text
    assert "INVALID: page beyond page table" in text


def test_pagerep_command_and_reset_memory() -> None:
    shell, output = make_shell()
    shell.execute('pagerep fifo 3 "1 2 3 4 1 2 5 1 2 3 4 5"')
    shell.execute("mem init 32")
    shell.execute("reset")
    shell.execute("mem")
    text = output.getvalue()
    assert "PAGEREP algo=FIFO frames=3 faults=9 hits=3" in text
    assert text.endswith("ERR STATE: run mem init <KB> first\n")
