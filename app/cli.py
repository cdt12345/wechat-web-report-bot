"""命令行入口：python -m app <run|daemon|check|init|test-send>。"""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

from . import __version__
from .config import AppConfig, load_config
from .errors import BotError
from .pipeline import RunOutcome, run_job
from .senders import clear_sender_cache, get_sender
from .utils import setup_logging

_STATUS_LABEL = {
    "success": "成功",
    "skipped": "跳过",
    "preview": "预览",
    "failed": "失败",
}


def _print_outcome(outcome: RunOutcome, show_text: bool = False) -> None:
    label = _STATUS_LABEL.get(outcome.status, outcome.status)
    line = f"[{label}] {outcome.job_id}：{outcome.detail}"
    if outcome.deliveries:
        line += f"（{', '.join(outcome.deliveries)}）"
    print(line)
    if show_text and outcome.rendered:
        print("-" * 60)
        print(outcome.rendered)
        print("-" * 60)


def cmd_init(args: argparse.Namespace) -> int:
    target = Path(args.config).expanduser().resolve()
    source = Path(__file__).resolve().parent.parent / "config.example.yaml"
    if target.exists() and not args.force:
        print(f"配置文件已存在：{target}（如需覆盖请加 --force）")
        return 0
    if not source.exists():
        print(f"找不到示例配置：{source}")
        return 1
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target)
    for sub in ("state", "logs"):
        (target.parent / sub).mkdir(exist_ok=True)
    print(f"已生成配置文件：{target}")
    print("下一步：")
    print("  1. 编辑 config.yaml，修改 source / extract / targets")
    print("  2. python -m app check --config config.yaml")
    print("  3. python -m app run --config config.yaml --job daily_demo --dry-run")
    return 0


def cmd_check(args: argparse.Namespace) -> int:
    config = load_config(args.config)
    print(f"配置 OK：{config.path}")
    print(f"时区：{config.timezone}")
    print(f"状态文件：{config.state_file}")
    print("发送通道：")
    for name, cfg in config.senders.items():
        print(f"  - {name}（type={cfg.get('type')}）")
    print("任务：")
    for job in config.jobs:
        targets = ", ".join(
            f"{t['sender']}→{t.get('to') or '-'}" for t in job.targets
        )
        state = "启用" if job.enabled else "禁用"
        print(
            f"  - {job.id}｜{state}｜schedule={job.schedule or '-'}｜send_as={job.send_as}"
            f"｜targets={targets}｜模板={job.template.name}"
        )
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    config = load_config(args.config)
    setup_logging(config.log_dir, verbose=args.verbose)
    if args.job:
        jobs = [config.job(job_id) for job_id in args.job]
    else:
        jobs = [job for job in config.jobs if job.enabled or args.force or args.dry_run]
    if not jobs:
        print("没有可执行的任务（全部 enabled: false）")
        return 0
    failed = 0
    for job in jobs:
        outcome = run_job(config, job, dry_run=args.dry_run, force=args.force)
        _print_outcome(outcome, show_text=args.dry_run)
        if not outcome.ok:
            failed += 1
    return 1 if failed else 0


def cmd_daemon(args: argparse.Namespace) -> int:
    config = load_config(args.config)
    setup_logging(config.log_dir, verbose=args.verbose)
    from .scheduler import run_daemon

    run_daemon(config, job_ids=args.job)
    return 0


def cmd_test_send(args: argparse.Namespace) -> int:
    config = load_config(args.config)
    setup_logging(config.log_dir, verbose=args.verbose)
    clear_sender_cache()
    sender = get_sender(args.sender, config, use_cache=False)
    if args.image:
        detail = sender.send_file(args.to, Path(args.image).expanduser().resolve())
    else:
        detail = sender.send_text(args.to, args.text)
    print(f"发送成功：{detail}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m app",
        description="网页数据定时抓取 → 模板渲染 → 微信推送",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="从 config.example.yaml 生成 config.yaml")
    p_init.add_argument("--config", default="config.yaml")
    p_init.add_argument("--force", action="store_true", help="覆盖已存在的配置文件")
    p_init.set_defaults(func=cmd_init)

    p_check = sub.add_parser("check", help="校验配置并列出任务")
    p_check.add_argument("--config", default="config.yaml")
    p_check.set_defaults(func=cmd_check)

    p_run = sub.add_parser("run", help="执行一次任务（可配合系统计划任务）")
    p_run.add_argument("--config", default="config.yaml")
    p_run.add_argument("--job", action="append", help="只执行指定 job，可重复指定；省略则执行所有启用的 job")
    p_run.add_argument("--dry-run", action="store_true", help="只抓取+渲染+写预览，不发送")
    p_run.add_argument("--force", action="store_true", help="忽略“内容未变化”与 enabled: false")
    p_run.add_argument("-v", "--verbose", action="store_true")
    p_run.set_defaults(func=cmd_run)

    p_daemon = sub.add_parser("daemon", help="常驻进程，按 cron 表达式定时执行")
    p_daemon.add_argument("--config", default="config.yaml")
    p_daemon.add_argument("--job", action="append", help="只调度指定 job，可重复指定")
    p_daemon.add_argument("-v", "--verbose", action="store_true")
    p_daemon.set_defaults(func=cmd_daemon)

    p_test = sub.add_parser("test-send", help="用指定通道发送一条测试消息")
    p_test.add_argument("--config", default="config.yaml")
    p_test.add_argument("--sender", required=True)
    p_test.add_argument("--to", help="好友备注名 / 群名（wxauto、wechatauto 必填）")
    p_test.add_argument("--text", default="这是一条来自 wechat-web-report-bot 的测试消息 ✅")
    p_test.add_argument("--image", help="改为发送指定图片 / 文件")
    p_test.add_argument("-v", "--verbose", action="store_true")
    p_test.set_defaults(func=cmd_test_send)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args) or 0)
    except BotError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("已中断")
        return 130


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
