"""部署凭据到期提醒的触发边界。"""

from datetime import datetime, timedelta, timezone
from pathlib import Path

from runpy import run_path

module = run_path(
    str(Path(__file__).resolve().parents[1] / "scripts/diagnostics/token_expiry.py")
)
reminder = module["reminder"]
_launch_agent = module["_launch_agent"]


def test_expiry_alert_window():
    """七天之前静默，跨时区和过期后仍准确提醒。"""
    expiry = datetime(2027, 1, 21, 14, 20, tzinfo=timezone(timedelta(hours=8)))
    start = expiry.replace(hour=0, minute=0).astimezone(timezone.utc) - timedelta(
        days=7
    )
    assert reminder("test", expiry, start - timedelta(seconds=1)) is None
    assert "即将到期" in reminder("test", expiry, start)
    assert "即将到期" in reminder("test", expiry, start + timedelta(hours=9))
    assert "已到期" in reminder("test", expiry, expiry)
    assert reminder("test", expiry + timedelta(days=30), expiry) is None
    job = _launch_agent("test", expiry, Path("/tmp/ops test.py"))
    assert job["RunAtLoad"] and job["StartCalendarInterval"]["Hour"] == 9
    assert job["ProgramArguments"][-2:] == ["test", expiry.isoformat()]


def test_periodic_rotation_and_failure(monkeypatch):
    """90 天只提示轮换，服务异常与未能取证分别告警。"""
    from subprocess import CompletedProcess, TimeoutExpired

    probe = module["periodic_notice"]
    issued = datetime(2026, 12, 22, 18, 20, tzinfo=timezone(timedelta(hours=8)))
    observed = CompletedProcess([], 0, "renewed_at=1797934912 ttl_seconds=2592000\n")
    monkeypatch.setattr("subprocess.run", lambda *a, **kw: observed)
    assert probe("test", issued, issued + timedelta(days=89), []) is None
    assert "轮换" in probe("test", issued, issued + timedelta(days=90), [])
    observed.returncode = 1
    assert "未确认" in probe("test", issued, issued, [])
    observed.returncode = 0
    observed.stdout = ""
    assert "未确认" in probe("test", issued, issued, [])

    def timeout(*args, **kwargs):
        raise TimeoutExpired("probe", 35)

    monkeypatch.setattr("subprocess.run", timeout)
    assert "无法检查" in probe("test", issued, issued, [])
