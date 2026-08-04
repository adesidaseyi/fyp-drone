"""
timing.py — per-stage latency measurement for the CV pipeline.

WHY MEDIAN AND P95, NOT THE MEAN
--------------------------------
For a real-time (drone) pipeline the *average* frame time is misleading. Say
you process 1000 frames at a steady 8 ms, but 20 of them hit a 120 ms hiccup
(a garbage-collection pause, an SD-card write, the OS scheduling something
else). The mean barely moves — but those 20 frames are exactly the jitter that
makes control feel laggy and unpredictable.

So we report:
  * **median (p50)** — the "typical" frame, unaffected by a few outliers.
  * **p95** — the "bad-but-not-freak" case: 95% of frames were at least this
    fast. This is the number to size your real-time budget against. If p95 for
    the whole pipeline creeps above ~33 ms you can no longer hold 30 fps.

Usage::

    timer = StageTimer()
    with timer.measure("capture"):
        frame, ts = cam.read()
    with timer.measure("process"):
        result = do_cv_work(frame)
    ...
    print(timer.format_report())
"""

from __future__ import annotations

import time
from collections import defaultdict
from contextlib import contextmanager
from typing import Dict, List


def percentile(samples: List[float], pct: float) -> float:
    """Linear-interpolated percentile (same method as numpy's default).

    `pct` is 0..100. Returns NaN for an empty list so a missing stage doesn't
    crash the report.
    """
    if not samples:
        return float("nan")
    ordered = sorted(samples)
    if len(ordered) == 1:
        return ordered[0]
    # Position of the percentile on a 0..(n-1) index scale, then blend the two
    # neighbouring samples.
    rank = (pct / 100.0) * (len(ordered) - 1)
    lo = int(rank)
    hi = min(lo + 1, len(ordered) - 1)
    frac = rank - lo
    return ordered[lo] * (1.0 - frac) + ordered[hi] * frac


class StageTimer:
    """Accumulates per-stage timing samples (in milliseconds) and summarises
    them as median / p95 / mean / max."""

    def __init__(self) -> None:
        # stage name -> list of durations in ms. defaultdict so the first
        # measure() of a stage doesn't need any setup.
        self._samples: Dict[str, List[float]] = defaultdict(list)

    @contextmanager
    def measure(self, stage: str):
        """Time the wrapped block and record it under `stage`.

        Uses time.perf_counter() — the highest-resolution monotonic clock
        Python exposes, and the right tool for timing short code sections.
        The `finally` makes sure we still record the time even if the block
        raises.
        """
        t0 = time.perf_counter()
        try:
            yield
        finally:
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            self._samples[stage].append(elapsed_ms)

    def add(self, stage: str, elapsed_ms: float) -> None:
        """Manually record a sample (e.g. a duration you measured yourself)."""
        self._samples[stage].append(elapsed_ms)

    def stats(self) -> Dict[str, Dict[str, float]]:
        """Return {stage: {count, median, p95, mean, max}} in ms."""
        out: Dict[str, Dict[str, float]] = {}
        for stage, samples in self._samples.items():
            out[stage] = {
                "count": len(samples),
                "median": percentile(samples, 50),
                "p95": percentile(samples, 95),
                "mean": sum(samples) / len(samples) if samples else float("nan"),
                "max": max(samples) if samples else float("nan"),
            }
        return out

    def format_report(self) -> str:
        """Pretty, aligned table of the per-stage stats. All times in ms."""
        stats = self.stats()
        if not stats:
            return "(no timing samples collected)"

        header = f"{'stage':<14}{'n':>7}{'median':>10}{'p95':>10}{'mean':>10}{'max':>10}"
        lines = [header, "-" * len(header)]
        for stage, s in stats.items():
            lines.append(
                f"{stage:<14}{int(s['count']):>7}"
                f"{s['median']:>10.2f}{s['p95']:>10.2f}"
                f"{s['mean']:>10.2f}{s['max']:>10.2f}"
            )
        lines.append("(all values in milliseconds)")
        return "\n".join(lines)
