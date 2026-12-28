from datetime import date, time

import pytest
from apscheduler.schedulers.asyncio import AsyncIOScheduler

from builders import at, dt
from conftest import D
from pendler.models import BERLIN, DayPlan, Settings
from pendler.scheduler import Jobs, schedule
from pendler.texts import REMIND_WEEK, WEEK_COPIED, WEEK_EMPTY


class JobsEnv:
    def __init__(self, env, now):
        self.repo, self.sent = env.repo, []
        self.now = now

        async def send(m):
            self.sent.append(m)

        self.jobs = Jobs(env.svc, env.repo, send, clock=lambda: self.now)


@pytest.fixture
def jobs_env(env):
    return JobsEnv(env, at("06:00"))


@pytest.fixture
def sched():
    return AsyncIOScheduler(timezone=BERLIN)


def _field(trig, name):
    return str(trig.fields[trig.FIELD_NAMES.index(name)])


def test_schedule_times(sched, jobs_env):
    schedule(sched, jobs_env.jobs, Settings(summary_time=time(6, 15)))
    trig = sched.get_job("morning").trigger
    assert _field(trig, "hour") == "6" and _field(trig, "minute") == "15"
    assert trig.timezone.key == "Europe/Berlin"
    assert {j.id for j in sched.get_jobs()} == {"morning", "sunday_ask", "sunday_remind", "monday_autocopy", "routes", "termine",
                                                "rain_out", "rain_home", "evening"}


def test_reschedule_replaces(sched, jobs_env):
    schedule(sched, jobs_env.jobs, Settings())
    schedule(sched, jobs_env.jobs, Settings(summary_time=time(5, 50)))
    morning = [j for j in sched.get_jobs() if j.id == "morning"]
    assert len(morning) == 1 and _field(morning[0].trigger, "minute") == "50"


async def test_morning_skips_home_day(jobs_env):
    jobs_env.repo.save_day(DayPlan(D, False))
    await jobs_env.jobs.morning()
    assert jobs_env.sent == []


async def test_morning_sends_and_marks(jobs_env):
    jobs_env.repo.save_day(DayPlan(D, True))
    await jobs_env.jobs.morning()
    assert len(jobs_env.sent) == 1 and "Что надеть" in jobs_env.sent[0].text
    assert jobs_env.repo.get_meta("last_summary_ok")


async def test_sunday_remind_only_if_unanswered(jobs_env):
    jobs_env.now = dt("2026-12-20 21:00")
    jobs_env.repo.set_meta("week_answered:2026-12-21", "1")
    await jobs_env.jobs.sunday_remind()
    assert jobs_env.sent == []
    jobs_env.repo.set_meta("week_answered:2026-12-21", "")
    await jobs_env.jobs.sunday_remind()
    assert jobs_env.sent[0].text == REMIND_WEEK and jobs_env.sent[0].buttons[-1][1] == "wk:save:20261221"


async def test_monday_autocopy(jobs_env):
    jobs_env.now = dt("2026-12-21 05:00")
    await jobs_env.jobs.monday_autocopy()
    assert jobs_env.sent[-1].text == WEEK_EMPTY
    jobs_env.repo.save_day(DayPlan(date(2026, 12, 14), True))
    await jobs_env.jobs.monday_autocopy()
    assert jobs_env.sent[-1].text == WEEK_COPIED and jobs_env.repo.get_day(date(2026, 12, 21)).office


async def test_autocopy_keeps_marked_days(jobs_env):
    """Отметил день и не нажал «Сохранить»: автокопия не должна затереть неделю."""
    jobs_env.repo.save_day(DayPlan(date(2026, 12, 15), True))
    jobs_env.repo.save_day(DayPlan(date(2026, 12, 22), False))
    jobs_env.now = dt("2026-12-21 05:00")
    await jobs_env.jobs.monday_autocopy()
    assert jobs_env.sent == [] and jobs_env.repo.get_day(date(2026, 12, 22)).office is False


def test_main_imports():
    import pendler.main  # noqa: F401  сборка импортируется без сети и токенов
