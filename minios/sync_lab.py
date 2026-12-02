"""Real-thread synchronization demonstrations for MiniOS."""

from __future__ import annotations

import math
import threading
from collections import deque
from dataclasses import dataclass
from time import perf_counter
from typing import Callable

from .errors import MiniOSError


EventCallback = Callable[[str], None]


class EventLogger:
    """Serialize live messages produced by multiple worker threads."""

    def __init__(self, callback: EventCallback | None = None) -> None:
        self._callback = callback
        self._lock = threading.Lock()
        self._sequence = 0
        self.events: list[str] = []

    def emit(self, actor: str, action: str) -> None:
        with self._lock:
            self._sequence += 1
            message = f"EVENT {self._sequence:04d} {actor} {action}"
            self.events.append(message)
            if self._callback is not None:
                self._callback(message)


@dataclass(frozen=True, slots=True)
class BufferResult:
    produced: int
    consumed: int
    remaining: int
    maximum_size: int
    events: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class RaceResult:
    expected: int
    unlocked: int
    locked: int

    @property
    def lost_updates(self) -> int:
        return self.expected - self.unlocked


@dataclass(frozen=True, slots=True)
class PhilosopherResult:
    eat_counts: tuple[int, ...]
    events: tuple[str, ...]

    @property
    def all_ate(self) -> bool:
        return all(count > 0 for count in self.eat_counts)


def run_bounded_buffer(
    thread_count: int = 4,
    seconds: float = 1.0,
    callback: EventCallback | None = None,
) -> BufferResult:
    """Run producers and consumers over a five-slot bounded buffer."""
    # Lectures 8-9 synchronization: mutex plus empty/full counting semaphores.
    _validate_thread_run(thread_count, seconds)
    buffer: deque[int] = deque()
    mutex = threading.Lock()
    empty = threading.Semaphore(5)
    full = threading.Semaphore(0)
    stop = threading.Event()
    logger = EventLogger(callback)
    totals = {"produced": 0, "consumed": 0, "maximum": 0, "next": 0}
    producer_count = max(1, thread_count // 2)
    consumer_count = thread_count - producer_count

    def producer(number: int) -> None:
        while not stop.is_set():
            if not empty.acquire(timeout=0.05):
                continue
            with mutex:
                item = totals["next"]
                totals["next"] += 1
                buffer.append(item)
                totals["produced"] += 1
                totals["maximum"] = max(totals["maximum"], len(buffer))
                size = len(buffer)
            logger.emit(f"producer-{number}", f"PRODUCE item={item} size={size}")
            full.release()
            stop.wait(0.01)

    def consumer(number: int) -> None:
        while not stop.is_set():
            if not full.acquire(timeout=0.05):
                continue
            with mutex:
                item = buffer.popleft()
                totals["consumed"] += 1
                size = len(buffer)
            logger.emit(f"consumer-{number}", f"CONSUME item={item} size={size}")
            empty.release()
            stop.wait(0.01)

    threads = [
        threading.Thread(target=producer, args=(i,), name=f"producer-{i}")
        for i in range(producer_count)
    ] + [
        threading.Thread(target=consumer, args=(i,), name=f"consumer-{i}")
        for i in range(consumer_count)
    ]
    _run_for_duration(threads, stop, seconds)
    return BufferResult(
        totals["produced"], totals["consumed"], len(buffer),
        totals["maximum"], tuple(logger.events),
    )


def run_race(iterations: int = 1_000_000) -> RaceResult:
    """Increment a shared counter without and then with a mutex."""
    # Lectures 8-9 race condition: force read-modify-write interleavings, then lock them.
    if iterations <= 0:
        raise MiniOSError("VALUE", "iterations must be greater than 0")
    unlocked_counter = [0]
    checkpoint = max(1, iterations // 1000)
    barrier = threading.Barrier(2)

    def unlocked_worker() -> None:
        for index in range(iterations):
            value = unlocked_counter[0]
            if index % checkpoint == 0:
                barrier.wait()
            unlocked_counter[0] = value + 1

    unlocked_threads = [threading.Thread(target=unlocked_worker) for _ in range(2)]
    for thread in unlocked_threads:
        thread.start()
    for thread in unlocked_threads:
        thread.join()

    locked_counter = [0]
    mutex = threading.Lock()

    def locked_worker() -> None:
        for _ in range(iterations):
            with mutex:
                locked_counter[0] += 1

    locked_threads = [threading.Thread(target=locked_worker) for _ in range(2)]
    for thread in locked_threads:
        thread.start()
    for thread in locked_threads:
        thread.join()
    return RaceResult(iterations * 2, unlocked_counter[0], locked_counter[0])


def run_philosophers(
    philosopher_count: int = 5,
    seconds: float = 1.0,
    callback: EventCallback | None = None,
) -> PhilosopherResult:
    """Run a deadlock-free dining-philosophers demonstration."""
    # Lectures 8-9 deadlock prevention: allow at most N-1 contenders for forks.
    _validate_thread_run(philosopher_count, seconds)
    forks = [threading.Lock() for _ in range(philosopher_count)]
    room = threading.Semaphore(philosopher_count - 1)
    stop = threading.Event()
    logger = EventLogger(callback)
    counts = [0] * philosopher_count

    def philosopher(number: int) -> None:
        left = forks[number]
        right = forks[(number + 1) % philosopher_count]
        while not stop.is_set():
            if not room.acquire(timeout=0.05):
                continue
            left_acquired = left.acquire(timeout=0.05)
            right_acquired = False
            try:
                if left_acquired:
                    right_acquired = right.acquire(timeout=0.05)
                if left_acquired and right_acquired:
                    counts[number] += 1
                    logger.emit(f"P{number}", f"EAT count={counts[number]}")
                    stop.wait(0.005)
            finally:
                if right_acquired:
                    right.release()
                if left_acquired:
                    left.release()
                room.release()
            stop.wait(0.002)

    threads = [
        threading.Thread(target=philosopher, args=(i,), name=f"philosopher-{i}")
        for i in range(philosopher_count)
    ]
    _run_for_duration(threads, stop, seconds)
    return PhilosopherResult(tuple(counts), tuple(logger.events))


def _run_for_duration(
    threads: list[threading.Thread], stop: threading.Event, seconds: float
) -> None:
    deadline = perf_counter() + seconds
    for thread in threads:
        thread.start()
    stop.wait(max(0.0, deadline - perf_counter()))
    stop.set()
    for thread in threads:
        thread.join(timeout=1.0)
    if any(thread.is_alive() for thread in threads):
        raise MiniOSError("THREAD", "worker thread did not stop")


def _validate_thread_run(thread_count: int, seconds: float) -> None:
    if not math.isfinite(seconds):
        raise MiniOSError("VALUE", "seconds must be finite")
    if thread_count < 2:
        raise MiniOSError("VALUE", "thread count must be at least 2")
    if thread_count > 32:
        raise MiniOSError("VALUE", "thread count must not exceed 32")
    if seconds <= 0:
        raise MiniOSError("VALUE", "seconds must be greater than 0")
    if seconds > 60:
        raise MiniOSError("VALUE", "seconds must not exceed 60")
