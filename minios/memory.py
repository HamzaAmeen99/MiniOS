"""Contiguous allocation, paging translation, and page replacement."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

from .errors import MiniOSError


@dataclass(slots=True)
class MemoryBlock:
    """One allocated block or free hole, measured in KB."""

    start: int
    size: int
    pid: int | None = None

    @property
    def end(self) -> int:
        return self.start + self.size

    @property
    def is_free(self) -> bool:
        return self.pid is None


@dataclass(frozen=True, slots=True)
class Translation:
    page: int
    offset: int
    frame: int
    physical: int


@dataclass(frozen=True, slots=True)
class ReplacementStep:
    reference: int
    frames: tuple[int | None, ...]
    fault: bool


@dataclass(frozen=True, slots=True)
class PageReplacementResult:
    algorithm: str
    frame_count: int
    faults: int
    hits: int
    steps: tuple[ReplacementStep, ...]


class MemoryManager:
    """Own contiguous memory and per-process page-table state."""

    def __init__(self) -> None:
        self.total_kb: int | None = None
        self.blocks: list[MemoryBlock] = []
        self.page_size: int | None = None
        self.page_tables: dict[int, list[int]] = {}

    def initialize(self, total_kb: int) -> None:
        """Create one free region and discard prior contiguous allocations."""
        if total_kb <= 0:
            raise MiniOSError("VALUE", "memory size must be greater than 0 KB")
        self.total_kb = total_kb
        self.blocks = [MemoryBlock(0, total_kb)]

    def allocate(self, pid: int, size_kb: int, policy: str) -> MemoryBlock:
        """Allocate a block using first, best, or worst fit."""
        # Lectures 12-13 memory concept: select a suitable external hole and split it.
        self._require_initialized()
        if pid <= 0:
            raise MiniOSError("VALUE", "pid must be greater than 0")
        if size_kb <= 0:
            raise MiniOSError("VALUE", "allocation size must be greater than 0 KB")
        normalized = policy.lower()
        if normalized not in {"first", "best", "worst"}:
            raise MiniOSError("VALUE", "allocation policy must be first, best, or worst")
        candidates = [
            (index, block)
            for index, block in enumerate(self.blocks)
            if block.is_free and block.size >= size_kb
        ]
        if not candidates:
            raise MiniOSError("MEM", f"cannot allocate {size_kb} KB contiguously")
        if normalized == "first":
            index, hole = candidates[0]
        elif normalized == "best":
            index, hole = min(candidates, key=lambda item: (item[1].size, item[1].start))
        else:
            index, hole = max(candidates, key=lambda item: (item[1].size, -item[1].start))
        allocated = MemoryBlock(hole.start, size_kb, pid)
        replacement = [allocated]
        if hole.size > size_kb:
            replacement.append(MemoryBlock(hole.start + size_kb, hole.size - size_kb))
        self.blocks[index : index + 1] = replacement
        return allocated

    def free(self, pid: int) -> int:
        """Release every contiguous allocation owned by a PID and coalesce holes."""
        # Lectures 12-13 memory concept: freeing adjacent regions removes false fragmentation.
        self._require_initialized()
        released = 0
        for block in self.blocks:
            if block.pid == pid:
                released += block.size
                block.pid = None
        if released == 0:
            raise MiniOSError("PID", f"PID {pid} has no allocated memory")
        merged: list[MemoryBlock] = []
        for block in self.blocks:
            if merged and merged[-1].is_free and block.is_free:
                merged[-1].size += block.size
            else:
                merged.append(block)
        self.blocks = merged
        return released

    def fragmentation(self) -> tuple[int, int, int]:
        """Return total holes, largest hole, and external fragmentation."""
        self._require_initialized()
        holes = [block.size for block in self.blocks if block.is_free]
        total = sum(holes)
        largest = max(holes, default=0)
        return total, largest, total - largest

    def set_page_size(self, size_bytes: int) -> None:
        if size_bytes <= 0:
            raise MiniOSError("VALUE", "page size must be greater than 0 bytes")
        self.page_size = size_bytes

    def set_page_table(self, pid: int, frames: Sequence[int]) -> None:
        if pid <= 0:
            raise MiniOSError("VALUE", "pid must be greater than 0")
        if not frames:
            raise MiniOSError("VALUE", "page table must contain at least one frame")
        if any(frame < 0 for frame in frames):
            raise MiniOSError("VALUE", "frame numbers must be nonnegative")
        self.page_tables[pid] = list(frames)

    def translate(self, pid: int, logical: int) -> Translation | None:
        """Translate a logical byte address through a single-level page table."""
        # Lectures 12-13 paging concept: split logical address into page and offset.
        if self.page_size is None:
            raise MiniOSError("STATE", "set pagesize before translating addresses")
        if pid not in self.page_tables:
            raise MiniOSError("PID", f"PID {pid} has no page table")
        if logical < 0:
            raise MiniOSError("VALUE", "logical address must be nonnegative")
        page, offset = divmod(logical, self.page_size)
        table = self.page_tables[pid]
        if page >= len(table):
            return None
        frame = table[page]
        return Translation(page, offset, frame, frame * self.page_size + offset)

    def _require_initialized(self) -> None:
        if self.total_kb is None:
            raise MiniOSError("STATE", "run mem init <KB> first")


def format_memory(manager: MemoryManager) -> str:
    """Format the memory map and fragmentation measurements."""
    manager._require_initialized()
    lines = [f"MEMORY total={manager.total_kb}KB"]
    for block in manager.blocks:
        owner = "FREE" if block.is_free else f"PID={block.pid}"
        lines.append(f"[{block.start}-{block.end}) {owner} SIZE={block.size}KB")
    total, largest, external = manager.fragmentation()
    lines.append(
        f"TOTAL_HOLES_KB={total} LARGEST_HOLE_KB={largest} "
        f"EXTERNAL_FRAGMENTATION_KB={external}"
    )
    return "\n".join(lines)


def page_replace(
    algorithm: str, frame_count: int, references: Sequence[int]
) -> PageReplacementResult:
    """Simulate FIFO, LRU, or optimal page replacement."""
    # Lectures 12-13 paging concept: replace resident pages when all frames are occupied.
    normalized = algorithm.lower()
    if normalized not in {"fifo", "lru", "opt"}:
        raise MiniOSError("ALGO", f"unknown page-replacement algorithm '{algorithm}'")
    if frame_count <= 0:
        raise MiniOSError("VALUE", "frame count must be greater than 0")
    if not references:
        raise MiniOSError("VALUE", "reference string must not be empty")
    if any(reference < 0 for reference in references):
        raise MiniOSError("VALUE", "page references must be nonnegative")
    frames: list[int | None] = [None] * frame_count
    fifo_pointer = 0
    last_used: dict[int, int] = {}
    faults = 0
    steps: list[ReplacementStep] = []
    for index, reference in enumerate(references):
        fault = reference not in frames
        if fault:
            faults += 1
            if None in frames:
                slot = frames.index(None)
            elif normalized == "fifo":
                slot = fifo_pointer
            elif normalized == "lru":
                slot = min(range(frame_count), key=lambda i: last_used[frames[i]])  # type: ignore[index]
            else:
                slot = _optimal_slot(frames, references, index + 1)
            frames[slot] = reference
            if normalized == "fifo":
                fifo_pointer = (slot + 1) % frame_count
        last_used[reference] = index
        steps.append(ReplacementStep(reference, tuple(frames), fault))
    return PageReplacementResult(
        normalized, frame_count, faults, len(references) - faults, tuple(steps)
    )


def format_replacement(result: PageReplacementResult) -> str:
    """Format page replacement trace and totals."""
    lines: list[str] = []
    for step in result.steps:
        frames = ",".join("-" if item is None else str(item) for item in step.frames)
        outcome = "FAULT" if step.fault else "HIT"
        lines.append(f"REF={step.reference} FRAMES=[{frames}] {outcome}")
    lines.append(
        f"PAGEREP algo={result.algorithm.upper()} frames={result.frame_count} "
        f"faults={result.faults} hits={result.hits}"
    )
    return "\n".join(lines)


def _optimal_slot(
    frames: Sequence[int | None], references: Sequence[int], start: int
) -> int:
    future_positions: list[float] = []
    for page in frames:
        try:
            future_positions.append(references.index(page, start))
        except ValueError:
            future_positions.append(float("inf"))
    return max(range(len(frames)), key=lambda index: future_positions[index])
