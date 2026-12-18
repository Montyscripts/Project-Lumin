#!/usr/bin/env python3
"""Background task manager — talk while Lumin works.

The user's ask (Dec 15, 2026): hold a conversation with Lumin while it does
things in the background, the way a background worker works — the fix round
ran in the background while the conversation kept going, and the result
came back when it was done. Before this, Lumin blocked the conversation
while a long task (search, model pull, file work) ran.

Design (kept deliberately small and additive — nothing synchronous was
rewritten):

* ``BackgroundTaskManager`` owns a registry of jobs. Each job runs on its
  own daemon thread, so the conversation loop never blocks on it.
* ``start(label, func, *args, **kwargs)`` launches a job and returns a
  short task id (``task-1``, ``task-2``, ...).
* ``collect_completed()`` returns every job that has finished since the
  last collection and marks it delivered, so a result is delivered exactly
  once — the agent calls this at the top of every ``process_query`` turn
  and hands the finished results to the user before answering the new
  message.
* ``status_summary()`` / ``get(task_id)`` let the user ask "what's
  running?" / "is my search done?" at any time.
* A job records its label, status (``running`` / ``done`` / ``failed``),
  result text, error, and timestamps. Failures are captured, never raised
  into the conversation loop — a failed background job reports its error
  as its result instead of crashing the chat.

Thread-safety: one lock guards the registry dict; job results are plain
strings, written once by the worker thread before the status flips.
"""

import threading
import time
from typing import Any, Callable, Dict, List, Optional


class BackgroundTask:
    """One background job and its outcome."""

    def __init__(self, task_id: str, label: str):
        self.task_id = task_id
        self.label = label
        self.status = "running"  # running | done | failed
        self.result: Optional[str] = None
        self.error: Optional[str] = None
        self.started_at = time.time()
        self.finished_at: Optional[float] = None
        self.delivered = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "task_id": self.task_id,
            "label": self.label,
            "status": self.status,
            "result": self.result,
            "error": self.error,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "delivered": self.delivered,
        }


class BackgroundTaskManager:
    """Runs long jobs on background threads; the chat loop polls for results.

    Usage in the agent: ``start()`` when the user asks for something long
    "in the background"; ``collect_completed()`` at the top of each
    ``process_query`` turn to deliver finished results; ``status_summary()``
    when the user asks what is running.
    """

    def __init__(self):
        self._lock = threading.Lock()
        self._tasks: Dict[str, BackgroundTask] = {}
        self._counter = 0

    def start(self, label: str, func: Callable[..., str],
              *args: Any, **kwargs: Any) -> str:
        """Launch ``func(*args, **kwargs)`` on a background thread.

        Returns the task id. ``func`` should return a short result string;
        exceptions are captured and stored as a failed task, never raised.
        """
        with self._lock:
            self._counter += 1
            task_id = f"task-{self._counter}"
            task = BackgroundTask(task_id, label)
            self._tasks[task_id] = task

        def _run():
            try:
                result = func(*args, **kwargs)
                with self._lock:
                    task.result = "" if result is None else str(result)
                    task.status = "done"
                    task.finished_at = time.time()
            except Exception as e:  # noqa: BLE001 — captured, not swallowed
                with self._lock:
                    task.error = str(e)
                    task.result = f"That background job failed: {e}"
                    task.status = "failed"
                    task.finished_at = time.time()

        thread = threading.Thread(target=_run, name=f"lumin-bg-{task_id}",
                                  daemon=True)
        thread.start()
        return task_id

    def get(self, task_id: str) -> Optional[BackgroundTask]:
        with self._lock:
            return self._tasks.get(task_id)

    def list_tasks(self) -> List[BackgroundTask]:
        with self._lock:
            return list(self._tasks.values())

    def running_tasks(self) -> List[BackgroundTask]:
        return [t for t in self.list_tasks() if t.status == "running"]

    def collect_completed(self) -> List[BackgroundTask]:
        """Finished jobs not yet delivered to the user, oldest first.

        Marks each returned job delivered, so a result is handed over
        exactly once.
        """
        out = []
        with self._lock:
            for task in self._tasks.values():
                if task.status in ("done", "failed") and not task.delivered:
                    task.delivered = True
                    out.append(task)
        out.sort(key=lambda t: t.finished_at or 0)
        return out

    def status_summary(self) -> str:
        """One short human-readable line per job, newest last."""
        tasks = self.list_tasks()
        if not tasks:
            return "No background tasks yet. Ask me to run something in the background and I'll keep working on it while we talk."
        lines = []
        for task in tasks:
            if task.status == "running":
                elapsed = int(time.time() - task.started_at)
                lines.append(f"- {task.task_id}: {task.label} — still running ({elapsed}s so far)")
            elif task.status == "done":
                state = "done — result delivered" if task.delivered else "done — result ready"
                lines.append(f"- {task.task_id}: {task.label} — {state}")
            else:
                lines.append(f"- {task.task_id}: {task.label} — didn't finish (something went wrong on my end)")
        return "Background tasks:\n" + "\n".join(lines)
