"""POSIX supervisor for bounded nightly experiments. Never activates strategies."""

import argparse
import fcntl
import hashlib
import json
import os
import shutil
import signal
import subprocess
import sys
import time
from contextlib import closing
from datetime import date, datetime
from pathlib import Path

from services.evolve import resources as res
from services.evolve.charter import scenarios
from services.evolve.lab import ZONE
from services.evolve.research import API

TASKS = {
    "charter": ("治理研究", 120),
    "goals": ("目标研究", 120),
    "autopilot": ("自主实验", 60),
    "metric_audit": ("评价研究", 225),
    "designer": ("模型实验", 185),
    "research": ("", 110),
}
NAMES = {
    "charter": "治理检查",
    "goals": "目标观察",
    "autopilot": "自主实验",
    "metric_audit": "评价研究",
    "designer": "算法提案",
    "research": "外部资料",
}
OPTIONAL = {"research", "designer", "autopilot", "metric_audit"}


def fingerprint(task):
    folder = Path(__file__).parent
    paths = [folder / (task + ".py"), folder / "resources.py", folder / "sustain.py"]
    if task in OPTIONAL:
        paths.extend(
            [
                API / "evals/cases.json",
                folder / "autopilot.py",
                folder / "research.py",
                folder / "metric_checks.json",
                folder.parent / "local_search/query.py",
                folder.parent / "local_search/tokenize.py",
                API / "data/lessons.json",
            ]
        )
    if task == "charter":
        paths.append(folder / "governance.py")
    if task in ("goals", "charter", "metric_audit"):
        paths.append(folder / "metric_audit.py")
    h = hashlib.sha256()
    for path in paths:
        h.update(hashlib.sha256(path.read_bytes()).digest() if path.exists() else b"-")
    if task in OPTIONAL:
        for name in ("local_index.db", "local_index.db-wal"):
            path = API / "data" / name
            if path.exists():
                stat = path.stat()
                h.update(f"{stat.st_mtime_ns}:{stat.st_size}".encode())
    return h.hexdigest()


def pressure(root, cfg):
    if (root / "PAUSE").exists():
        return "手动暂停"
    if shutil.disk_usage(root).free < cfg["min_free_mb"] * 1024 * 1024:
        return "磁盘空间不足"
    if os.getloadavg()[0] * 100 > cfg["max_load_percent"] * (os.cpu_count() or 1):
        return "系统负载过高"
    return ""


def plan(db, day, task, key, cfg, busy):
    rows = db.execute(
        "SELECT * FROM jobs WHERE task=? ORDER BY id DESC LIMIT 100", (task,)
    ).fetchall()
    last = rows[0] if rows else None
    if busy and (task in OPTIONAL or busy != "系统负载过高"):
        return busy
    if any(r["day"] == day and r["fingerprint"] == key for r in rows):
        return "今日已执行"
    if res.usage(db, day)["seconds"] >= cfg["seconds"]:
        return "日运行时间耗尽"
    if last and last["fingerprint"] == key:
        streak = 0
        for r in rows:
            if (
                r["fingerprint"] != key
                or r["state"] != last["state"]
                or r["outcome"] != last["outcome"]
            ):
                break
            streak += 1
        age = (date.fromisoformat(day) - date.fromisoformat(last["day"])).days
        if age < cfg["cooldown_days"]:
            if last["state"] == "failed" and streak >= cfg["max_failures"]:
                return "连续失败，等待恢复"
            if (
                task in OPTIONAL
                and last["outcome"] == "flat"
                and streak >= cfg["pause_after_flat"]
            ):
                return "连续无改善，等待新数据"
            if (
                task in ("designer", "autopilot", "metric_audit")
                and last["state"] == "done"
                and Path(last["path"]).is_file()
            ):
                return "输入未变，复用记录"
    return ""


def launch(cmd, env, timeout):
    with subprocess.Popen(
        cmd,
        cwd=API,
        env=env,
        start_new_session=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
    ) as child:
        try:
            output, _ = child.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(child.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            child.communicate()
            raise
        if child.returncode:
            raise subprocess.CalledProcessError(child.returncode, cmd)
        return output.strip()


def read_result(root, task, output):
    folder = Path(
        output if task == "research" else json.loads(output)["path"]
    ).resolve()
    if not folder.is_relative_to(root):
        raise ValueError("结果目录异常")
    path = folder / "report.json"
    data = json.loads(path.read_text())
    if task == "charter":
        if data["passed"] != len(data["tests"]):
            raise ValueError("治理检查失败")
        outcome = "checked"
    elif task == "goals":
        outcome = "observed"
    elif task == "metric_audit":
        outcome = "review" if data["metrics"]["errors"] else "checked"
    else:
        check = data.get("experiment", data)
        if "after" not in check:
            outcome = "insufficient"
        elif (
            check.get("wins")
            and not check.get("losses")
            and check.get("selection", {}).get("dev_pass", True)
        ):
            outcome = "review"
        else:
            outcome = "flat"
    return str(path), outcome


def execute(db, root, day, task, key, cfg, runner=launch):
    sub, cap = TASKS[task]
    timeout = min(cap, cfg["seconds"] - res.usage(db, day)["seconds"])
    if timeout <= 0:
        raise res.Deferred("日运行时间耗尽")
    command = [
        sys.executable,
        "-B",
        "-m",
        "services.evolve." + task,
        "--out",
        str(root / sub),
    ]
    if task == "goals":
        command.append("research")
    with db:
        job = db.execute(
            "INSERT INTO jobs(day,task,fingerprint,state,seconds) VALUES(?,?,?,'running',?)",
            (day, task, key, timeout),
        ).lastrowid
    start = time.monotonic()
    state, outcome, path, reason = "failed", "", "", ""
    try:
        env = dict(os.environ, SOH_RESEARCH_ROOT=str(root), SOH_RESEARCH_JOB=str(job))
        previous = (
            sorted(root.glob(day.replace("-", "") + "-*/report.json"))
            if task == "research"
            else []
        )
        if previous:
            path, outcome = read_result(root, task, str(previous[-1].parent))
            state = "reused"
        else:
            output = runner(command, env, timeout)
            path, outcome = read_result(root, task, output)
            state = "done"
            if task != "research":
                meta = json.loads(output)
                if not any(
                    meta.get(k)
                    for k in ("fresh", "new_proposals", "new_call", "new_calls")
                ):
                    reason = "已复用历史模型或实验记录"
    except (
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        OSError,
        subprocess.SubprocessError,
    ) as exc:
        blocked = db.execute("SELECT reason FROM jobs WHERE id=?", (job,)).fetchone()[0]
        if blocked:
            state, reason = "deferred", blocked
        else:
            reason = type(exc).__name__
    duration = time.monotonic() - start
    with db:
        db.execute(
            "UPDATE jobs SET state=?,seconds=?,outcome=?,path=?,reason=? WHERE id=?",
            (state, duration, outcome, path, reason, job),
        )
    return db.execute("SELECT * FROM jobs WHERE id=?", (job,)).fetchone()


def detail(task, path):
    data = json.loads(Path(path).read_text())
    if task == "charter":
        return f"情景检查 {data['passed']}/{len(data['tests'])}"
    if task == "goals":
        return "观察数据仅保留在本地目标报告"
    if task == "metric_audit":
        m = data["metrics"]
        return f"虚构题误报 {m['old_false']}/{m['other']} → {m['new_false']}/{m['other']}，待人审"
    x = data.get("experiment", data)
    if "after" not in x:
        return "资料不足"
    old, new = x["before"], x["after"]
    return f"固定正例前三 {old['hits']}/{old['positive']} → {new['hits']}/{new['positive']}，反例空返回 {new['empty']}/{new['negative']}"


def supervise(root, db, day, cfg, runner=launch):
    with db:
        db.execute(
            "UPDATE jobs SET state='failed', reason='上次中断' WHERE state='running'"
        )
    checks = scenarios()
    passed = sum(r["ok"] for r in checks)
    results = []
    for task in TASKS:
        block = (
            pressure(root, cfg) if checks and passed == len(checks) else "治理检查异常"
        )
        try:
            key = fingerprint(task)
        except OSError:
            key = ""
            block = "输入文件暂不可读"
        if datetime.now(ZONE).date().isoformat() != day:
            block = "日期已变化"
        reason = plan(db, day, task, key, cfg, block)
        if reason:
            row = db.execute(
                "SELECT * FROM jobs WHERE task=? AND fingerprint=? AND day=? ORDER BY id DESC LIMIT 1",
                (task, key, day),
            ).fetchone()
            if not row and reason in ("输入未变，复用记录", "连续无改善，等待新数据"):
                row = db.execute(
                    "SELECT * FROM jobs WHERE task=? AND fingerprint=? ORDER BY id DESC LIMIT 1",
                    (task, key),
                ).fetchone()
        else:
            row = execute(db, root, day, task, key, cfg, runner)
        item = {
            "task": task,
            "state": row["state"] if row else "skipped",
            "reason": reason or (row["reason"] if row else ""),
            "outcome": row["outcome"] if row else "",
            "source_day": row["day"] if row else None,
        }
        if row and row["reason"] and reason:
            item["reason"] += " · " + row["reason"]
        if row and row["path"]:
            try:
                item["detail"] = detail(task, row["path"])
                item["path"] = row["path"]
            except (OSError, ValueError, KeyError, TypeError):
                item["detail"] = "历史报告无法读取"
        item["today"] = dict(
            db.execute(
                """SELECT COUNT(*) runs,COALESCE(ROUND(SUM(seconds),3),0) seconds,
            (SELECT COUNT(*) FROM requests WHERE day=? AND job IN
                (SELECT id FROM jobs WHERE day=? AND task=?)) calls
            FROM jobs WHERE day=? AND task=?""",
                (day, day, task, day, task),
            ).fetchone()
        )
        results.append(item)
    return {
        "date": day,
        "governance": [passed, len(checks)],
        "limits": cfg,
        "usage": res.usage(db, day),
        "tasks": results,
    }


def markdown(report):
    used = report["usage"]
    cfg = report["limits"]
    ok, total = report["governance"]
    lines = [
        "# SuperOPCHub 资源与实验复盘 · " + report["date"],
        f"本地治理情景 {ok}/{total}。本报告只统计纳入调度的搜索研究任务，独立个人复盘和线上服务另计。",
        f"当天任务用时 {used['seconds']:.2f}/{cfg['seconds']} 秒，模型请求 {used['calls']}/{cfg['calls']} 次，输入 {used['input_bytes']}/{cfg['input_bytes']} 字节，输出预留 {used['output_tokens']}/{cfg['output_tokens']} tokens。",
        f"服务商已回报输入 {used['actual_input']}、输出 {used['actual_output']} tokens。缺少用量回执 {used['unreported']} 次。",
        (
            "未配置单价与金额预算，不推算实际费用。"
            if cfg["budget_fen"] is None
            else f"预留 {used['reserved_fen']}/{cfg['budget_fen']} 分，按每次预留计，不是账单。"
        ),
        "## 任务状态",
    ]
    states = {
        "skipped": "暂缓",
        "failed": "失败",
        "deferred": "配额不足",
        "done": "完成",
        "reused": "复用当天记录",
    }
    for item in report["tasks"]:
        title = NAMES[item["task"]]
        state = states[item["state"]]
        reason = item["reason"]
        if reason.startswith(("输入未变，复用记录", "连续无改善，等待新数据")):
            state = "本轮跳过"
        line = f"{title} · {state}"
        if reason:
            line += " · " + reason
        stats = item["today"]
        line += f" · 今日 {stats['runs']} 次调度，{stats['seconds']:.2f} 秒，{stats['calls']} 次模型请求"
        if item.get("detail"):
            line += " · " + item["detail"]
        if item.get("path"):
            file = Path(item["path"])
            if file.with_name("复盘.md").exists():
                file = file.with_name("复盘.md")
            line += f"　[记录 {item['source_day']}](<{file}>)"
        lines.append(line)
    lines.append(
        "复用结果不算新增证据。验证改善只触发人工复核。若连续没有改善，等待输入变化或冷却期结束。"
    )
    return "\n\n".join(lines) + "\n"


def atomic(path, body):
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(body)
    if tmp.read_text() != body:
        raise OSError("回读失败")
    tmp.replace(path)


def run(root):
    root = root.expanduser().resolve()
    if root.is_relative_to(API.parent.resolve()):
        raise ValueError("研究目录应在源码仓库之外")
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    with (root / "supervisor.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        cfg = res.limits(root)
        day = datetime.now(ZONE).date().isoformat()
        with closing(res.connect(root)) as db:
            report = supervise(root, db, day, cfg)
        out = root / "资源调度" / day
        out.mkdir(parents=True, exist_ok=True)
        atomic(out / "report.json", json.dumps(report, ensure_ascii=False, indent=2))
        atomic(out / "复盘.md", markdown(report))
        return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    os.umask(0o077)
    print(run(parser.parse_args().out))
