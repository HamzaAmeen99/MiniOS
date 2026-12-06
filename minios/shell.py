"""Interactive and scripted command shell for MiniOS."""

from __future__ import annotations

import shlex
import sys
import threading
from pathlib import Path
from typing import TextIO

from .banker import BankerSystem, format_banker, parse_pid
from .errors import MiniOSError
from .memory import MemoryManager, format_memory, format_replacement, page_replace
from .pcb import ProcessTable
from .scheduler import animation_frames, format_result, schedule
from .sync_lab import run_bounded_buffer, run_philosophers, run_race


HELP_TEXT = """COMMANDS:
  help
  load <file>
  ps
  spawn <name> <arrival> <burst> <priority>
  kill <pid>
  sched <fcfs|sjf|srtf|rr|priority> [quantum] [--animate]
  sync <bounded-buffer|race|philosophers> [threads] [seconds]
  bankers <file>
  request <pid> <r1> [r2 ...]
  mem [init <KB>]
  malloc <pid> <KB> <first|best|worst>
  free <pid>
  pagesize <bytes>
  pagetable <pid> <f0> [f1 ...]
  translate <pid> <logical>
  pagerep <fifo|lru|opt> <frames> <reference string>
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
        self.banker_system: BankerSystem | None = None
        self.memory = MemoryManager()
        self.running = True
        self._output_lock = threading.Lock()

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
                "sync": self._sync,
                "bankers": self._bankers,
                "request": self._request,
                "mem": self._mem,
                "malloc": self._malloc,
                "free": self._free,
                "pagesize": self._pagesize,
                "pagetable": self._pagetable,
                "translate": self._translate,
                "pagerep": self._pagerep,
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

    def _sync(self, values: list[str]) -> None:
        # Lectures 8-9 synchronization: run real worker threads and report invariants.
        if not values:
            raise MiniOSError(
                "ARG", "usage: sync <bounded-buffer|race|philosophers> [threads] [seconds]"
            )
        problem = values[0].lower()
        if problem == "race":
            self._expect_count(values, 1, "sync race")
            result = run_race()
            self._print(
                f"RACE unlocked expected={result.expected} actual={result.unlocked} "
                f"lost={result.lost_updates}"
            )
            self._print(
                f"RACE locked expected={result.expected} actual={result.locked} lost=0"
            )
            return
        if len(values) > 3:
            raise MiniOSError("ARG", f"usage: sync {problem} [threads] [seconds]")
        default_threads = 4 if problem == "bounded-buffer" else 5
        thread_count = self._integer("threads", values[1]) if len(values) >= 2 else default_threads
        seconds = self._seconds(values[2]) if len(values) == 3 else 1.0
        if problem == "bounded-buffer":
            result = run_bounded_buffer(thread_count, seconds, self._print)
            self._print(
                f"SYNC bounded-buffer produced={result.produced} consumed={result.consumed} "
                f"buffer={result.remaining} max_buffer={result.maximum_size}"
            )
        elif problem == "philosophers":
            result = run_philosophers(thread_count, seconds, self._print)
            counts = ",".join(f"P{i}={count}" for i, count in enumerate(result.eat_counts))
            self._print(f"SYNC philosophers {counts} all_ate={result.all_ate}")
        else:
            raise MiniOSError("CMD", f"unknown synchronization problem '{problem}'")

    def _bankers(self, values: list[str]) -> None:
        self._expect_count(values, 1, "bankers <file>")
        self.banker_system = BankerSystem.from_file(values[0])
        self._print(format_banker(self.banker_system))

    def _request(self, values: list[str]) -> None:
        if self.banker_system is None:
            raise MiniOSError("STATE", "run bankers <file> first")
        if len(values) < 2:
            raise MiniOSError("ARG", "usage: request <pid> <r1> [r2 ...]")
        pid = parse_pid(values[0])
        resources = [self._integer("resource", value) for value in values[1:]]
        self._print(self.banker_system.request(pid, resources))

    def _mem(self, values: list[str]) -> None:
        if not values:
            self._print(format_memory(self.memory))
            return
        if len(values) == 2 and values[0].lower() == "init":
            size = self._integer("memory size", values[1])
            self.memory.initialize(size)
            self._print(f"MEMORY_INITIALIZED={size}KB")
            return
        raise MiniOSError("ARG", "usage: mem [init <KB>]")

    def _malloc(self, values: list[str]) -> None:
        self._expect_count(values, 3, "malloc <pid> <KB> <first|best|worst>")
        pid = self._integer("pid", values[0])
        size = self._integer("allocation size", values[1])
        block = self.memory.allocate(pid, size, values[2])
        self._print(
            f"ALLOCATED PID={pid} START={block.start} SIZE={block.size}KB "
            f"POLICY={values[2].lower()}"
        )

    def _free(self, values: list[str]) -> None:
        self._expect_count(values, 1, "free <pid>")
        pid = self._integer("pid", values[0])
        released = self.memory.free(pid)
        self._print(f"FREED PID={pid} SIZE={released}KB")

    def _pagesize(self, values: list[str]) -> None:
        self._expect_count(values, 1, "pagesize <bytes>")
        size = self._integer("page size", values[0])
        self.memory.set_page_size(size)
        self._print(f"PAGESIZE={size}")

    def _pagetable(self, values: list[str]) -> None:
        if len(values) < 2:
            raise MiniOSError("ARG", "usage: pagetable <pid> <f0> [f1 ...]")
        pid = self._integer("pid", values[0])
        frames = [self._integer("frame", value) for value in values[1:]]
        self.memory.set_page_table(pid, frames)
        self._print(f"PAGETABLE PID={pid} PAGES={len(frames)}")

    def _translate(self, values: list[str]) -> None:
        self._expect_count(values, 2, "translate <pid> <logical>")
        pid = self._integer("pid", values[0])
        logical = self._integer("logical address", values[1])
        result = self.memory.translate(pid, logical)
        if result is None:
            self._print("INVALID: page beyond page table")
        else:
            self._print(
                f"PAGE={result.page} OFFSET={result.offset} FRAME={result.frame} "
                f"PHYSICAL={result.physical}"
            )

    def _pagerep(self, values: list[str]) -> None:
        if len(values) < 3:
            raise MiniOSError(
                "ARG", "usage: pagerep <fifo|lru|opt> <frames> <reference string>"
            )
        algorithm = values[0]
        frame_count = self._integer("frame count", values[1])
        reference_text = " ".join(values[2:]).replace(",", " ")
        references = [
            self._integer("page reference", value) for value in reference_text.split()
        ]
        self._print(format_replacement(page_replace(algorithm, frame_count, references)))

    def _reset(self, values: list[str]) -> None:
        self._expect_count(values, 0, "reset")
        self.table.reset()
        self.banker_system = None
        self.memory = MemoryManager()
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
    def _seconds(value: str) -> float:
        try:
            return float(value)
        except ValueError as exc:
            raise MiniOSError("VALUE", "seconds must be a number") from exc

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
        with self._output_lock:
            self.output.write(f"{text}\n")
            self.output.flush()

    def _print_error(self, error: MiniOSError) -> None:
        self._print(str(error))
