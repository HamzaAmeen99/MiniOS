"""Tests for real-thread synchronization demonstrations."""

from __future__ import annotations

from minios.sync_lab import run_bounded_buffer, run_philosophers, run_race


def test_bounded_buffer_preserves_capacity_and_accounting() -> None:
    live_events: list[str] = []
    result = run_bounded_buffer(4, 0.08, live_events.append)
    assert result.maximum_size <= 5
    assert result.produced - result.consumed == result.remaining
    assert result.produced > 0 and result.consumed > 0
    assert live_events == list(result.events)


def test_race_loses_updates_and_lock_fixes_total() -> None:
    result = run_race(20_000)
    assert result.unlocked < result.expected
    assert result.lost_updates > 0
    assert result.locked == result.expected


def test_every_philosopher_eats_without_deadlock() -> None:
    result = run_philosophers(5, 0.12)
    assert result.all_ate
    assert len(result.eat_counts) == 5
    assert all(count > 0 for count in result.eat_counts)
