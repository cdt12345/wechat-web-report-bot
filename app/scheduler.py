"""常驻进程调度（APScheduler）：按每个 job 的 schedule（5 段 cron 表达式）定时执行。

只在需要“一直开着电脑跑服务”时使用；Windows 上更推荐 scripts/register_task.ps1
注册系统计划任务，由系统在指定时间拉起一次 run，进程跑完即退出，更省资源也更稳。
"""

from __future__ import annotations

import logging
from zoneinfo import ZoneInfo

from .config import AppConfig, JobConfig
from .errors import ConfigError
from .pipeline import run_job

logger = logging.getLogger("webreport.scheduler")


def run_daemon(config: AppConfig, job_ids: list[str] | None = None) -> None:
    try:
        from apscheduler.schedulers.blocking import BlockingScheduler
        from apscheduler.triggers.cron import CronTrigger
    except ImportError as exc:  # pragma: no cover
        raise ConfigError("daemon 模式需要 APScheduler：pip install apscheduler") from exc

    tz = ZoneInfo(config.timezone)
    scheduler = BlockingScheduler(timezone=tz)

    jobs: list[JobConfig] = []
    for job in config.jobs:
        if job_ids and job.id not in job_ids:
            continue
        if not job.enabled:
            logger.info("跳过已禁用的任务：%s", job.id)
            continue
        if not job.schedule:
            logger.warning("任务 %s 没有配置 schedule，daemon 模式不会调度它", job.id)
            continue
        jobs.append(job)

    if not jobs:
        raise ConfigError("没有可调度的任务：请为 job 配置 schedule: \"分 时 日 月 周\" 并确保 enabled: true")

    for job in jobs:
        trigger = CronTrigger.from_crontab(job.schedule, timezone=tz)
        scheduler.add_job(
            _execute,
            trigger,
            args=[config, job],
            id=job.id,
            name=job.id,
            max_instances=1,
            coalesce=True,
            misfire_grace_time=int((job.options or {}).get("misfire_grace_time", 3600)),
            replace_existing=True,
        )
        logger.info("已注册定时任务 %s：%s（时区 %s）", job.id, job.schedule, config.timezone)

    logger.info("调度器已启动，Ctrl+C 退出")
    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        logger.info("调度器已停止")


def _execute(config: AppConfig, job: JobConfig) -> None:
    try:
        run_job(config, job)
    except Exception:  # pragma: no cover - 调度线程兜底，避免一个任务异常拖垮调度器
        logger.exception("任务 %s 执行时出现未预期异常", job.id)
