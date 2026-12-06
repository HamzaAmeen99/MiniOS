"""Tests for contiguous memory, paging, and page replacement."""

from __future__ import annotations

import pytest

from minios.errors import MiniOSError
from minios.memory import MemoryManager, format_memory, page_replace


def fragmented_manager() -> MemoryManager:
    manager = MemoryManager()
    manager.initialize(100)
    for pid, size in [(1, 10), (2, 20), (3, 10), (4, 30), (5, 10)]:
        manager.allocate(pid, size, "first")
    manager.free(2)
    manager.free(4)
    return manager


def test_first_fit_uses_first_suitable_hole() -> None:
    block = fragmented_manager().allocate(6, 15, "first")
    assert block.start == 10


def test_best_fit_uses_smallest_suitable_hole() -> None:
    block = fragmented_manager().allocate(6, 25, "best")
    assert (block.start, block.size) == (40, 25)


def test_worst_fit_uses_largest_hole() -> None:
    block = fragmented_manager().allocate(6, 15, "worst")
    assert block.start == 40


def test_free_coalesces_adjacent_holes_and_all_pid_blocks() -> None:
    manager = MemoryManager()
    manager.initialize(50)
    manager.allocate(1, 10, "first")
    manager.allocate(2, 10, "first")
    manager.allocate(1, 10, "first")
    assert manager.free(1) == 20
    manager.free(2)
    assert [(block.start, block.size, block.pid) for block in manager.blocks] == [(0, 50, None)]


def test_fragmentation_reports_total_largest_and_external() -> None:
    manager = fragmented_manager()
    assert manager.fragmentation() == (70, 30, 40)
    text = format_memory(manager)
    assert "TOTAL_HOLES_KB=70" in text
    assert "LARGEST_HOLE_KB=30" in text
    assert "EXTERNAL_FRAGMENTATION_KB=40" in text


def test_failed_allocation_does_not_change_map() -> None:
    manager = fragmented_manager()
    before = [(block.start, block.size, block.pid) for block in manager.blocks]
    with pytest.raises(MiniOSError) as error:
        manager.allocate(9, 31, "first")
    assert error.value.code == "MEM"
    assert [(block.start, block.size, block.pid) for block in manager.blocks] == before


def test_assignment_translation_examples() -> None:
    manager = MemoryManager()
    manager.set_page_size(4096)
    manager.set_page_table(1, [5, 2, 7, 1])
    result = manager.translate(1, 9000)
    assert result is not None
    assert (result.page, result.offset, result.frame, result.physical) == (2, 808, 7, 29480)
    assert manager.translate(1, 16400) is None


def test_translation_requires_page_configuration() -> None:
    manager = MemoryManager()
    with pytest.raises(MiniOSError, match="pagesize"):
        manager.translate(1, 0)
    manager.set_page_size(4096)
    with pytest.raises(MiniOSError) as error:
        manager.translate(1, 0)
    assert error.value.code == "PID"


@pytest.mark.parametrize(
    ("algorithm", "faults"),
    [("fifo", 10), ("lru", 8), ("opt", 6)],
)
def test_page_replacement_algorithms(algorithm: str, faults: int) -> None:
    references = [1, 2, 3, 4, 1, 2, 5, 1, 2, 3, 4, 5]
    result = page_replace(algorithm, 4, references)
    assert result.faults == faults
    assert result.hits == len(references) - faults


def test_fifo_belady_anomaly() -> None:
    references = [1, 2, 3, 4, 1, 2, 5, 1, 2, 3, 4, 5]
    assert page_replace("fifo", 3, references).faults == 9
    assert page_replace("fifo", 4, references).faults == 10


def test_invalid_memory_inputs_are_shell_safe() -> None:
    manager = MemoryManager()
    with pytest.raises(MiniOSError):
        manager.allocate(1, 5, "first")
    manager.initialize(10)
    with pytest.raises(MiniOSError):
        manager.allocate(1, 5, "next")
    with pytest.raises(MiniOSError):
        page_replace("clock", 3, [1, 2])
