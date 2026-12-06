"""Process control blocks and the in-memory process table."""

from __future__ import annotations

import csv
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from .errors import MiniOSError


class ProcessState(str, Enum):
    """States used by the five-state process model."""

    NEW = "NEW"
    READY = "READY"
    RUNNING = "RUNNING"
    WAITING = "WAITING"
    TERMINATED = "TERMINATED"


@dataclass(slots=True)
class PCB:
    """A process control block containing scheduling-visible state."""

    pid: int
    name: str
    state: ProcessState
    arrival: int
    burst: int
    remaining: int
    priority: int
    first_run: int | None = None
    finish: int | None = None


@dataclass(frozen=True, slots=True)
class StateTransition:
    """One auditable process-state transition."""

    sequence: int
    pid: int
    previous: ProcessState | None
    current: ProcessState
    reason: str


_VALID_TRANSITIONS: dict[ProcessState, set[ProcessState]] = {
    ProcessState.NEW: {ProcessState.READY, ProcessState.TERMINATED},
    ProcessState.READY: {ProcessState.RUNNING, ProcessState.TERMINATED},
    ProcessState.RUNNING: {
        ProcessState.READY,
        ProcessState.WAITING,
        ProcessState.TERMINATED,
    },
    ProcessState.WAITING: {ProcessState.READY, ProcessState.TERMINATED},
    ProcessState.TERMINATED: set(),
}


class ProcessTable:
    """Own PCBs, PID allocation, validation, and transition history."""

    CSV_HEADER = ["pid", "name", "arrival", "burst", "priority"]

    def __init__(self) -> None:
        self._processes: dict[int, PCB] = {}
        self._transitions: list[StateTransition] = []
        self._next_pid = 1

    @property
    def processes(self) -> tuple[PCB, ...]:
        """Return PCBs ordered by PID without exposing the table mapping."""
        return tuple(self._processes[pid] for pid in sorted(self._processes))

    @property
    def transitions(self) -> tuple[StateTransition, ...]:
        """Return an immutable view of the transition history."""
        return tuple(self._transitions)

    def spawn(
        self,
        name: str,
        arrival: int,
        burst: int,
        priority: int,
        *,
        pid: int | None = None,
    ) -> PCB:
        """Create a NEW process and record its creation."""
        # Lecture 4 process concept: creation allocates and initializes a PCB.
        if not isinstance(name, str):
            raise MiniOSError("VALUE", "process name must not be empty")
        clean_name = name.strip()
        if not clean_name:
            raise MiniOSError("VALUE", "process name must not be empty")
        self._validate_nonnegative("arrival", arrival)
        self._validate_positive("burst", burst)
        self._validate_nonnegative("priority", priority)
        assigned_pid = self._next_pid if pid is None else pid
        self._validate_positive("pid", assigned_pid)
        if assigned_pid in self._processes:
            raise MiniOSError("PID", f"duplicate PID {assigned_pid}")
        pcb = PCB(
            pid=assigned_pid,
            name=clean_name,
            state=ProcessState.NEW,
            arrival=arrival,
            burst=burst,
            remaining=burst,
            priority=priority,
        )
        self._processes[assigned_pid] = pcb
        self._next_pid = max(self._next_pid, assigned_pid + 1)
        self._record(pcb.pid, None, ProcessState.NEW, "created")
        return pcb

    def get(self, pid: int) -> PCB:
        """Return a PCB or raise a shell-safe PID error."""
        try:
            return self._processes[pid]
        except KeyError as exc:
            raise MiniOSError("PID", f"PID {pid} does not exist") from exc

    def transition(self, pid: int, state: ProcessState, reason: str) -> PCB:
        """Apply a legal five-state-model transition."""
        pcb = self.get(pid)
        if state not in _VALID_TRANSITIONS[pcb.state]:
            raise MiniOSError(
                "STATE", f"cannot transition PID {pid} from {pcb.state.value} to {state.value}"
            )
        previous = pcb.state
        pcb.state = state
        self._record(pid, previous, state, reason)
        return pcb

    def kill(self, pid: int) -> PCB:
        """Terminate a live process."""
        pcb = self.get(pid)
        if pcb.state is ProcessState.TERMINATED:
            raise MiniOSError("STATE", f"PID {pid} is already terminated")
        self.transition(pid, ProcessState.TERMINATED, "killed")
        pcb.remaining = 0
        return pcb

    def reset(self) -> None:
        """Restore the process table to its initial empty state."""
        self._processes.clear()
        self._transitions.clear()
        self._next_pid = 1

    def load_csv(self, path: str | Path) -> int:
        """Atomically replace the process table from a workload CSV."""
        # Lecture 4 process concept: each validated workload row becomes a PCB.
        csv_path = Path(path)
        try:
            with csv_path.open("r", encoding="utf-8-sig", newline="") as handle:
                reader = csv.DictReader(handle, strict=True)
                if reader.fieldnames != self.CSV_HEADER:
                    expected = ",".join(self.CSV_HEADER)
                    raise MiniOSError("CSV", f"header must be {expected}")
                rows = list(reader)
        except MiniOSError:
            raise
        except csv.Error as exc:
            raise MiniOSError("CSV", f"malformed CSV: {exc}") from exc
        except (OSError, UnicodeError) as exc:
            raise MiniOSError("FILE", f"cannot read {csv_path}: {exc}") from exc

        candidate = ProcessTable()
        for line_number, row in enumerate(rows, start=2):
            try:
                if None in row or any(value is None for value in row.values()):
                    raise MiniOSError("VALUE", "expected exactly five fields")
                candidate.spawn(
                    row["name"],
                    self._parse_int("arrival", row["arrival"]),
                    self._parse_int("burst", row["burst"]),
                    self._parse_int("priority", row["priority"]),
                    pid=self._parse_int("pid", row["pid"]),
                )
            except MiniOSError as exc:
                raise MiniOSError("CSV", f"line {line_number}: {exc.message}") from exc
        self._processes = candidate._processes
        self._transitions = candidate._transitions
        self._next_pid = candidate._next_pid
        return len(rows)

    def _record(
        self,
        pid: int,
        previous: ProcessState | None,
        current: ProcessState,
        reason: str,
    ) -> None:
        self._transitions.append(
            StateTransition(len(self._transitions) + 1, pid, previous, current, reason)
        )

    @staticmethod
    def _parse_int(field: str, value: str) -> int:
        try:
            return int(value)
        except (TypeError, ValueError) as exc:
            raise MiniOSError("VALUE", f"{field} must be an integer") from exc

    @staticmethod
    def _validate_nonnegative(field: str, value: int) -> None:
        if value < 0:
            raise MiniOSError("VALUE", f"{field} must be at least 0")

    @staticmethod
    def _validate_positive(field: str, value: int) -> None:
        if value <= 0:
            raise MiniOSError("VALUE", f"{field} must be greater than 0")
