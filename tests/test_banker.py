"""Tests for Banker's safety and resource-request algorithms."""

from __future__ import annotations

from pathlib import Path

import pytest

from minios.banker import BankerSystem, format_banker, parse_pid
from minios.errors import MiniOSError


def lecture_system() -> BankerSystem:
    return BankerSystem.from_file("workloads/bankers.txt")


def test_lecture_example_need_and_safe_sequence() -> None:
    system = lecture_system()
    assert system.need == [
        [7, 4, 3], [1, 2, 2], [6, 0, 0], [0, 1, 1], [4, 3, 1]
    ]
    sequence = system.safe_sequence()
    assert sequence is not None
    assert sorted(sequence) == [0, 1, 2, 3, 4]
    assert "SAFE: <" in format_banker(system)


def test_unsafe_state() -> None:
    system = BankerSystem([0], [[0], [0]], [[1], [1]])
    assert system.safe_sequence() is None
    assert format_banker(system).endswith("UNSAFE")


def test_request_granted_and_updates_state() -> None:
    system = lecture_system()
    assert system.request(1, [1, 0, 2]) == "GRANTED"
    assert system.available == [2, 3, 0]
    assert system.allocation[1] == [3, 0, 2]


def test_request_denial_reasons_and_unsafe_rollback() -> None:
    system = lecture_system()
    assert system.request(1, [2, 0, 0]) == "DENIED (exceeds need)"
    assert system.request(0, [4, 0, 0]) == "DENIED (insufficient available)"
    before = (system.available.copy(), system.allocation[0].copy())
    assert system.request(0, [0, 0, 2]) == "DENIED (unsafe state)"
    assert (system.available, system.allocation[0]) == before


def test_parser_rejects_bad_matrix_width(tmp_path: Path) -> None:
    source = tmp_path / "bad.txt"
    source.write_text("available 1 2\nallocation\n0\nmax\n1 2\n", encoding="utf-8")
    with pytest.raises(MiniOSError) as error:
        BankerSystem.from_file(source)
    assert error.value.code == "FORMAT"


@pytest.mark.parametrize(("value", "pid"), [("P0", 0), ("p4", 4), ("3", 3)])
def test_parse_pid(value: str, pid: int) -> None:
    assert parse_pid(value) == pid
