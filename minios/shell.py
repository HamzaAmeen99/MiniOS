"""Interactive and scripted command shell for MiniOS."""

from __future__ import annotations

import shlex
import sys
from pathlib import Path
from typing import TextIO

from .errors import MiniOSError
from .pcb import ProcessTable
from .scheduler import animation_frames, format_result, schedule


HELP_TEXT = """COMMANDS:
  help
  load <file>
  ps
  spawn <name> <arrival> <burst> <priority>
  kill <pid>
  sched <fcfs|sjf|srtf|rr|priority> [quantum] [--animate]
  reset
  log
  exit"""


class MiniOSShell:
    """Dispatch MiniOS commands while keeping all failures inside the REPL."""

    def __init__(
        self,
        *,
        seed: int | None = None,
        output: TextIO | None = None,
    ) -> None:
        self.seed = seed
        self.output = output if output is not None else sys.stdout
        self.table = ProcessTable()
        self.running = True

    def execute(self, line: str) -> bool:
        """Execute one command and return whether the shell should continue."""
        # Lecture 4 shell concept: parse a command, dispatch it, and isolate failures.
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            return self.running
        try:
            arguments = shlex.split(stripped)
            command, *values = arguments
            handlers = {
                "help": self._help,
                "load": self._load,
                "ps": self._ps,
                "spawn": self._spawn,
                "kill": self._kill,
                "sched": self._sched,
                "reset": self._reset,
                "log": self._log,
                "exit": self._exit,
            }
            handler = handlers.get(command.lower())
            if handler is None:
                raise MiniOSError("CMD", f"unknown command '{command}'")
            handler(values)
        except ValueError as exc:
            self._print_error(MiniOSError("PARSE", str(exc)))
        except MiniOSError as exc:
            self._print_error(exc)
        except Exception:
            self._print_error(MiniOSError("INTERNAL", "unexpected command failure"))
        return self.running

    def run_interactive(self, input_stream: TextIO | None = None) -> int:
        """Run the prompt until exit or end-of-file."""
        # Lecture 4 shell concept: a REPL repeatedly accepts and dispatches commands.
        stream = input_stream if input_stream is not None else sys.stdin
        while self.running:
            try:
                if stream is sys.stdin:
                    line = input("minios> ")
                else:
                    self.output.write("minios> ")
                    self.output.flush()
                    line = stream.readline()
                    if line == "":
                        break
            except (EOFError, KeyboardInterrupt):
                self.output.write("\n")
                break
            self.execute(line)
        return 0

    def run_script(self, path: str | Path) -> int:
        """Execute commands from a UTF-8 text file."""
        script_path = Path(path)
        try:
            with script_path.open("r", encoding="utf-8") as handle:
                for line in handle:
                    if not self.execute(line):
                        break
        except (OSError, UnicodeError) as exc:
            self._print_error(MiniOSError("FILE", f"cannot read {script_path}: {exc}"))
            return 1
        return 0

    def _help(self, values: list[str]) -> None:
        self._expect_count(values, 0, "help")
        self._print(HELP_TEXT)

    def _load(self, values: list[str]) -> None:
        self._expect_count(values, 1, "load <file>")
        count = self.table.load_csv(values[0])
        self._print(f"LOADED={count}")

    def _ps(self, values: list[str]) -> None:
        # Lecture 4 PCB concept: ps presents the saved context of every process.
        self._expect_count(values, 0, "ps")
        headers = [
            "PID", "NAME", "STATE", "ARRIVAL", "BURST", "REMAINING",
            "PRIORITY", "FIRST_RUN", "FINISH",
        ]
        rows = [
            [
                str(pcb.pid), pcb.name, pcb.state.value, str(pcb.arrival),
                str(pcb.burst), str(pcb.remaining), str(pcb.priority),
                self._optional(pcb.first_run), self._optional(pcb.finish),
            ]
            for pcb in self.table.processes
        ]
        self._print_table(headers, rows)

    def _spawn(self, values: list[str]) -> None:
        self._expect_count(values, 4, "spawn <name> <arrival> <burst> <priority>")
        name, arrival, burst, priority = values
        pcb = self.table.spawn(
            name,
            self._integer("arrival", arrival),
            self._integer("burst", burst),
            self._integer("priority", priority),
        )
        self._print(f"PID={pcb.pid}")

    def _kill(self, values: list[str]) -> None:
        self._expect_count(values, 1, "kill <pid>")
        pcb = self.table.kill(self._integer("pid", values[0]))
        self._print(f"KILLED={pcb.pid}")

    def _sched(self, values: list[str]) -> None:
        # Lecture 7 scheduling concept: select a policy and report its simulation.
        usage = "sched <fcfs|sjf|srtf|rr|priority> [quantum] [--animate]"
        animate = "--animate" in values
        if values.count("--animate") > 1:
            raise MiniOSError("ARG", f"usage: {usage}")
        arguments = [value for value in values if value != "--animate"]
        if not arguments:
            raise MiniOSError("ARG", f"usage: {usage}")
        algorithm = arguments[0].lower()
        if algorithm == "rr":
            if len(arguments) != 2:
                raise MiniOSError("ARG", "usage: sched rr <quantum> [--animate]")
            quantum = self._integer("quantum", arguments[1])
        else:
            if len(arguments) != 1:
                raise MiniOSError("ARG", f"usage: sched {algorithm} [--animate]")
            quantum = None
        result = schedule(self.table.processes, algorithm, quantum)
        if animate:
            for frame in animation_frames(result):
                self._print(frame)
                self.output.flush()
        self._print(format_result(result))

    def _reset(self, values: list[str]) -> None:
        self._expect_count(values, 0, "reset")
        self.table.reset()
        self._print("RESET")

    def _log(self, values: list[str]) -> None:
        self._expect_count(values, 0, "log")
        headers = ["SEQ", "PID", "FROM", "TO", "REASON"]
        rows = [
            [
                str(item.sequence), str(item.pid),
                item.previous.value if item.previous is not None else "-",
                item.current.value, item.reason,
            ]
            for item in self.table.transitions
        ]
        self._print_table(headers, rows)

    def _exit(self, values: list[str]) -> None:
        self._expect_count(values, 0, "exit")
        self.running = False

    @staticmethod
    def _expect_count(values: list[str], expected: int, usage: str) -> None:
        if len(values) != expected:
            raise MiniOSError("ARG", f"usage: {usage}")

    @staticmethod
    def _integer(field: str, value: str) -> int:
        try:
            return int(value)
        except ValueError as exc:
            raise MiniOSError("VALUE", f"{field} must be an integer") from exc

    @staticmethod
    def _optional(value: int | None) -> str:
        return "-" if value is None else str(value)

    def _print_table(self, headers: list[str], rows: list[list[str]]) -> None:
        # Lecture 4 PCB concept: expose a stable tabular view of process state.
        widths = [len(header) for header in headers]
        for row in rows:
            for index, value in enumerate(row):
                widths[index] = max(widths[index], len(value))
        self._print(" ".join(value.ljust(widths[i]) for i, value in enumerate(headers)))
        for row in rows:
            self._print(" ".join(value.ljust(widths[i]) for i, value in enumerate(row)))

    def _print(self, text: str) -> None:
        self.output.write(f"{text}\n")

    def _print_error(self, error: MiniOSError) -> None:
        self._print(str(error))
