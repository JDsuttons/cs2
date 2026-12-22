"""Peak memory of this process while a block runs, sampled in a background thread."""

import threading

import psutil

SAMPLE_SECONDS = 0.02


class PeakMemory:
    """Context manager: `peak_mb` is the highest resident memory seen inside the block.

    Sampling every 20 ms can miss a spike shorter than that; the parser's allocations
    last seconds, so it reads within a few MB of the true peak.
    """

    def __init__(self) -> None:
        self._process = psutil.Process()
        self._stop = threading.Event()
        self._peak = 0
        self._thread = threading.Thread(target=self._watch, daemon=True)

    def _sample(self) -> None:
        self._peak = max(self._peak, self._process.memory_info().rss)

    def _watch(self) -> None:
        while not self._stop.wait(SAMPLE_SECONDS):
            self._sample()

    @property
    def peak_mb(self) -> float:
        self._sample()
        return self._peak / 2**20

    def __enter__(self) -> "PeakMemory":
        self._sample()
        self._thread.start()
        return self

    def __exit__(self, *exc) -> None:
        self._stop.set()
        self._thread.join()
        self._sample()
