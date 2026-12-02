"""Banker's safety and resource-request algorithms."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .errors import MiniOSError


@dataclass(slots=True)
class BankerSystem:
    """Resource-allocation state for Banker's algorithm."""

    available: list[int]
    allocation: list[list[int]]
    maximum: list[list[int]]

    def __post_init__(self) -> None:
        self._validate()

    @property
    def process_count(self) -> int:
        return len(self.allocation)

    @property
    def resource_count(self) -> int:
        return len(self.available)

    @property
    def need(self) -> list[list[int]]:
        return [
            [maximum - allocated for maximum, allocated in zip(max_row, alloc_row)]
            for max_row, alloc_row in zip(self.maximum, self.allocation)
        ]

    @classmethod
    def from_file(cls, path: str | Path) -> "BankerSystem":
        """Parse available, allocation, and max matrices from a text file."""
        # Lectures 10-11 deadlock avoidance: load the complete resource state.
        source = Path(path)
        try:
            lines = source.read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeError) as exc:
            raise MiniOSError("FILE", f"cannot read {source}: {exc}") from exc
        available: list[int] | None = None
        allocation: list[list[int]] = []
        maximum: list[list[int]] = []
        section: str | None = None
        for line_number, raw in enumerate(lines, start=1):
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            words = line.split()
            heading = words[0].lower()
            try:
                if heading == "available":
                    if available is not None or len(words) == 1:
                        raise MiniOSError("FORMAT", "invalid available row")
                    available = _integers(words[1:])
                    section = None
                elif heading == "allocation" and len(words) == 1:
                    section = "allocation"
                elif heading == "max" and len(words) == 1:
                    section = "max"
                elif section == "allocation":
                    allocation.append(_integers(words))
                elif section == "max":
                    maximum.append(_integers(words))
                else:
                    raise MiniOSError("FORMAT", "unexpected content")
            except MiniOSError as exc:
                raise MiniOSError("FORMAT", f"line {line_number}: {exc.message}") from exc
        if available is None:
            raise MiniOSError("FORMAT", "missing available row")
        return cls(available, allocation, maximum)

    def safe_sequence(self) -> list[int] | None:
        """Return a deterministic safe sequence, or None for an unsafe state."""
        # Lectures 10-11 safety algorithm: find processes whose Need fits Work.
        work = self.available.copy()
        finished = [False] * self.process_count
        sequence: list[int] = []
        while len(sequence) < self.process_count:
            selected = None
            for pid, row in enumerate(self.need):
                if not finished[pid] and _componentwise_le(row, work):
                    selected = pid
                    break
            if selected is None:
                return None
            work = [
                value + released
                for value, released in zip(work, self.allocation[selected])
            ]
            finished[selected] = True
            sequence.append(selected)
        return sequence

    def request(self, pid: int, resources: list[int]) -> str:
        """Apply the resource-request algorithm transactionally."""
        # Lectures 10-11 request algorithm: validate, tentatively allocate, then test safety.
        if pid < 0 or pid >= self.process_count:
            raise MiniOSError("PID", f"P{pid} does not exist")
        if len(resources) != self.resource_count:
            raise MiniOSError("ARG", f"request needs {self.resource_count} resource values")
        if any(value < 0 for value in resources):
            raise MiniOSError("VALUE", "request values must be nonnegative")
        if not _componentwise_le(resources, self.need[pid]):
            return "DENIED (exceeds need)"
        if not _componentwise_le(resources, self.available):
            return "DENIED (insufficient available)"
        old_available = self.available.copy()
        old_allocation = self.allocation[pid].copy()
        self.available = [value - asked for value, asked in zip(self.available, resources)]
        self.allocation[pid] = [
            value + asked for value, asked in zip(self.allocation[pid], resources)
        ]
        if self.safe_sequence() is None:
            self.available = old_available
            self.allocation[pid] = old_allocation
            return "DENIED (unsafe state)"
        return "GRANTED"

    def _validate(self) -> None:
        # Lectures 10-11 model: matrices must describe one consistent resource system.
        if not self.available:
            raise MiniOSError("FORMAT", "available must contain resources")
        if not self.allocation or len(self.allocation) != len(self.maximum):
            raise MiniOSError("FORMAT", "allocation and max must have equal nonzero rows")
        width = len(self.available)
        rows = self.allocation + self.maximum
        if any(len(row) != width for row in rows):
            raise MiniOSError("FORMAT", "matrix row width must match available")
        if any(value < 0 for row in rows for value in row) or any(
            value < 0 for value in self.available
        ):
            raise MiniOSError("VALUE", "resource values must be nonnegative")
        if any(
            allocated > maximum
            for alloc_row, max_row in zip(self.allocation, self.maximum)
            for allocated, maximum in zip(alloc_row, max_row)
        ):
            raise MiniOSError("VALUE", "allocation cannot exceed max")


def parse_pid(value: str) -> int:
    """Parse P0-style or integer process identifiers."""
    normalized = value[1:] if value.lower().startswith("p") else value
    try:
        return int(normalized)
    except ValueError as exc:
        raise MiniOSError("PID", f"invalid process identifier '{value}'") from exc


def format_banker(system: BankerSystem) -> str:
    """Format the Need matrix and safe/unsafe result."""
    headers = " ".join(f"R{index}" for index in range(system.resource_count))
    lines = ["NEED:", f"PID {headers}"]
    for pid, row in enumerate(system.need):
        lines.append(f"P{pid}  " + " ".join(str(value) for value in row))
    sequence = system.safe_sequence()
    if sequence is None:
        lines.append("UNSAFE")
    else:
        labels = ",".join(f"P{pid}" for pid in sequence)
        lines.append(f"SAFE: <{labels}>")
    return "\n".join(lines)


def _integers(values: list[str]) -> list[int]:
    try:
        return [int(value) for value in values]
    except ValueError as exc:
        raise MiniOSError("FORMAT", "resource values must be integers") from exc


def _componentwise_le(left: list[int], right: list[int]) -> bool:
    return all(first <= second for first, second in zip(left, right))
