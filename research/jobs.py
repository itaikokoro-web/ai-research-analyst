"""Research in the background: the interface stays responsive while work goes on.

Jobs live in the application's memory. Refreshing the page does not interrupt them, stopping
the server does.
"""

import logging
import time
import uuid
from dataclasses import dataclass, field
from threading import Lock, Thread

from research.clients.llm import LLMClient
from research.config import Settings
from research.errors import InputError, ResearchError, StoppedError, TopicError
from research.options import DEPTHS, check_options
from research.pipeline import prepare_plan, run_research
from research.progress import Progress
from research.schemas import ResearchOptions, RunInfo
from research.search_engine import SearchEngine
from research.storage import save_report

logger = logging.getLogger(__name__)

_jobs: dict[str, "Job"] = {}
_lock = Lock()


@dataclass
class Job:
    id: str
    options: ResearchOptions
    llm: LLMClient
    engine: SearchEngine
    progress: Progress
    started: float = field(default_factory=time.monotonic)
    finished: float | None = None
    status: str = "running"  # running, done, failed, stopped
    error: str = ""
    suggestions: list[str] = field(default_factory=list)
    report_id: str | None = None

    @property
    def seconds(self) -> float:
        return (self.finished or time.monotonic()) - self.started

    @property
    def is_running(self) -> bool:
        return self.status == "running"

    def stop(self) -> None:
        """Ask the job to stop. Requests already sent will finish and will be charged."""
        self.progress.stop.set()


def start_job(options: ResearchOptions, settings: Settings) -> Job:
    """Check the input and start the research. Only one runs at a time."""
    options = check_options(options)
    progress = Progress()
    # Clients are created before the start: a missing key shows up at once and for free.
    llm = LLMClient(settings, stop=progress.stop)
    engine = SearchEngine.from_settings(settings)
    with _lock:
        if current_job():
            raise InputError("Другое исследование ещё не закончено. Дождитесь его или остановите.")
        job = Job(uuid.uuid4().hex[:12], options, llm, engine, progress)
        _jobs[job.id] = job
    Thread(target=_work, args=(job, settings), daemon=True, name=f"research-{job.id}").start()
    return job


def get_job(job_id: str | None) -> Job | None:
    return _jobs.get(job_id or "")


def current_job() -> Job | None:
    return next((job for job in list(_jobs.values()) if job.is_running), None)


def _work(job: Job, settings: Settings) -> None:
    status = "failed"
    try:
        job.progress.start("plan")
        plan = prepare_plan(job.options, settings, job.llm)
        job.progress.plan = plan
        report = run_research(
            plan, settings, job.llm, job.engine, job.progress, DEPTHS[job.options.depth]
        )
        report.run = RunInfo(
            options=job.options,
            seconds=round(job.seconds, 1),
            cost_usd=job.llm.total_cost_usd,
            tavily_credits=job.engine.credits_used,
            warnings=job.progress.warnings,
        )
        job.report_id = save_report(report)
        status = "done"
    except StoppedError:
        status = "stopped"
    except TopicError as error:
        job.error, job.suggestions = str(error), error.suggestions
    except ResearchError as error:
        job.error = str(error)
    except Exception:
        # Without this the thread would die silently and the page would show "running" forever.
        logger.exception("Непредвиденная ошибка исследования")
        job.error = "Непредвиденная ошибка. Подробности записаны в logs/app.log."
    finally:
        job.finished = time.monotonic()
        job.status = status  # last: by now the interface sees the complete result
        logger.info("Исследование %s: %s, $%.4f", job.id, status, job.llm.total_cost_usd)
