"""Elapsed time for local Workbench jobs. The worker never accesses Qt widgets."""

from dataclasses import dataclass, field
from time import perf_counter

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QLabel


@dataclass
class JobTimes:
    requested: float = field(default_factory=perf_counter)
    started: float | None = None
    ready: float | None = None

    def begin(self):
        self.started = perf_counter()

    def end(self):
        self.ready = perf_counter()

    def pending(self, now):
        if self.ready is not None:
            state = "Receiving result"
        elif self.started is not None:
            state = "Running"
        else:
            state = "Queued"
        seconds = int(now - self.requested)
        reminder = " · Still waiting for completion" if seconds >= 8 else ""
        return f"{state} · {seconds} s{reminder}"

    def summary(self, now):
        queue = self.started - self.requested
        work = self.ready - self.started
        delivery = now - self.ready
        return (
            f"Queue {queue * 1000:.0f} ms · Work {work * 1000:.0f} ms · "
            f"Delivery {delivery * 1000:.0f} ms"
        )


class TaskProgress(QLabel):
    """Report time independently of success, failure or cancellation."""

    def __init__(self, title):
        super().__init__()
        self.title = title
        self.setObjectName("hint")
        self.setWordWrap(True)
        self.setTextFormat(Qt.PlainText)
        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.PreciseTimer)
        self.timer.timeout.connect(self.refresh)
        self.times = None
        self.hide()

    def watch(self, times):
        self.times = times
        self.refresh()
        self.show()
        self.timer.start(1000)

    def refresh(self):
        if self.times is not None:
            self.setText(f"{self.title} · {self.times.pending(perf_counter())}")

    def finish(self):
        # Imported data can also be handed to a page directly, without a worker.
        if self.times is None:
            return
        self.timer.stop()
        self.setText(f"Last {self.title.lower()} · {self.times.summary(perf_counter())}")
        self.times = None
