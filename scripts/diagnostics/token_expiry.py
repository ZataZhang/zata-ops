"""在 macOS 上按签发记录提醒轮换部署令牌，永不读取凭据。"""

from __future__ import annotations

import argparse
import json
import os
import plistlib
import re
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

_APPLE_SCRIPT = """on run argv
display notification (item 1 of argv) with title "部署令牌轮换提醒"
end run"""


def reminder(name: str, expiry: datetime, now: datetime) -> str | None:
    """按登记时区的日历提前七天提醒，过期后继续提醒直到登记新的期限。"""
    if now.astimezone(expiry.tzinfo).date() < expiry.date() - timedelta(days=7):
        return None
    deadline = expiry.astimezone().strftime("%Y-%m-%d %H:%M %Z")
    state = "已到期" if now >= expiry else "即将到期"
    return f"{name} 部署令牌{state}（{deadline}）。请轮换并更新提醒。"


def _launch_agent(name: str, expiry: datetime, script: Path) -> dict:
    return {
        "Label": f"org.zata.ops.token-expiry.{name}",
        "ProgramArguments": [
            "/usr/bin/python3",
            "-I",
            str(script),
            "check",
            name,
            expiry.isoformat(),
        ],
        "RunAtLoad": True,
        "StartCalendarInterval": {"Hour": 9, "Minute": 0},
    }


def _monitor_command(server: str, name: str) -> list[str]:
    """安装时从私有清单冻结只读连接参数，运行时无需访问配置库。"""
    from types import SimpleNamespace

    from zata_ops.app._inspect import InspectionOptions, _ssh_prefix
    from zata_ops.inventory import load_inventory

    inventory = load_inventory(Path("config/private/servers.toml"))
    host = next(entry for entry in inventory.servers if entry.name == server)
    prefix = _ssh_prefix(InspectionOptions(target=SimpleNamespace(server=host)))
    if not prefix:
        raise SystemExit("缺少已登记的 SSH 连接信息。")
    unit = f"openbao-renew@{name}-dokploy"
    command = (
        f"systemctl is-active --quiet {unit}.timer && "
        f"! systemctl is-failed --quiet {unit}.service && "
        f"journalctl -u {unit}.service --since '36 hours ago' -o cat --no-pager "
        "--grep='^renewed_at=[0-9]+ ttl_seconds=[0-9]+$' -n 1"
    )
    return [*prefix, command]


def periodic_notice(
    name: str, issued: datetime, now: datetime, command: list[str]
) -> str | None:
    """区分续期异常和建议轮换，轮换日不会主动停用令牌。"""
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=35)
    except (OSError, subprocess.TimeoutExpired):
        return f"{name} 无法检查部署令牌续期，请核查连接。"
    if result.returncode or not re.fullmatch(
        r"renewed_at=\d+ ttl_seconds=\d+", result.stdout.strip()
    ):
        return f"{name} 未确认最近 36 小时内续期成功，请检查定时器与服务日志。"
    if now.astimezone(issued.tzinfo).date() >= issued.date() + timedelta(days=90):
        return (
            f"{name} 到达 90 天轮换提醒日，自动续期正常。请安排更换并重新登记签发时间。"
        )
    return None


def _install(name: str, expiry: datetime, server: str | None) -> None:
    directory = Path.home() / "Library/Application Support/zata-ops/token-expiry"
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    script = directory / f"{name}.py"
    job = _launch_agent(name, expiry, script)
    if server:
        command = _monitor_command(server, name)
        job["ProgramArguments"].append("--periodic")
    plist = Path.home() / "Library/LaunchAgents" / (job["Label"] + ".plist")
    plist.parent.mkdir(parents=True, exist_ok=True)
    domain = f"gui/{os.getuid()}"
    target = domain + "/" + job["Label"]
    if plist.exists():
        existing = plistlib.loads(plist.read_bytes())
        if existing.get("ProgramArguments", [])[:3] != job["ProgramArguments"][:3]:
            raise SystemExit("同名任务不属于此脚本，未替换。")
        if (
            subprocess.run(
                ["launchctl", "print", target], capture_output=True
            ).returncode
            == 0
        ):
            subprocess.run(["launchctl", "bootout", target], check=True)
    if server:
        script.with_suffix(".json").write_text(json.dumps(command), encoding="utf-8")
    script.write_bytes(Path(__file__).read_bytes())
    plist.write_bytes(plistlib.dumps(job))
    subprocess.run(["launchctl", "bootstrap", domain, str(plist)], check=True)


def main() -> None:
    """安装或运行本机部署提醒，仅接收非敏感名称和含时区的到期时间。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["install", "check"])
    parser.add_argument("name")
    parser.add_argument("expiry", type=datetime.fromisoformat)
    parser.add_argument(
        "--server", help="安装周期令牌监控时指定登记的部署服务器，时间参数为签发时间"
    )
    parser.add_argument("--periodic", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if (
        not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,62}", args.name)
        or args.expiry.tzinfo is None
    ):
        parser.error("请使用小写字母、数字、短横线命名，并提供带时区的到期时间。")
    if args.action == "install":
        _install(args.name, args.expiry, args.server)
        return
    now = datetime.now(timezone.utc)
    if args.periodic:
        command = json.loads(
            Path(__file__).with_suffix(".json").read_text(encoding="utf-8")
        )
        message = periodic_notice(args.name, args.expiry, now, command)
    else:
        message = reminder(args.name, args.expiry, now)
    if message:
        subprocess.run(["/usr/bin/osascript", "-e", _APPLE_SCRIPT, message], check=True)


if __name__ == "__main__":
    main()
