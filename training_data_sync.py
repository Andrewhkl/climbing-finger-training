"""Local-only, per-day JSON export for CA finger training."""
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import hmac
import json
import math
import os
import re
import secrets
import tempfile
import threading

DATE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
MAX_BODY = 25 * 1024 * 1024
FORMAT_GUIDE = """# CA 指力训练数据

每天一个 UTF-8 JSON 文件，文件名是本地日期。文件由 CA 指力训练自动维护。

- force_unit：力量单位 kgf；curve_time_unit：曲线横坐标单位 ms。
- sessions：每轮原始记录；time 是本地开始时间，curve 中每个点为 [距本轮开始的毫秒数, 力量]，null 表示采样中断。demo 为 true 表示模拟，不是真实训练。
- analysis.valid_max_kgf 和 valid_hold_seconds：连续至少 1 秒、区间最高与最低相差不超过 1 kgf 的最高值及其维持时间，超过 250 毫秒的采样间隔会分段；invalid 表示记录异常。模拟值不会计入 daily_summary。
- daily_summary：当天有效最高值、对应维持时间和达标累计时间；缺少有效数据时为 null。
- workout_summaries：训练计划和各日期的达标统计。
- completion：当天是否由本人标记为已完成，updated_at_ms 为更新时间；完成状态.json 用于跨软件重启保留标记。
- 数据自动写入本机，不会上传互联网。训练过程中约每 5 秒同步一次。
"""


def _date_key(value):
    if not isinstance(value, str) or not DATE.fullmatch(value):
        raise ValueError("invalid date")
    date.fromisoformat(value)
    return value


def _revision(item):
    value = item.get("revision", 0)
    return value if isinstance(value, (int, float)) and math.isfinite(value) else 0


def _merge_records(old, new):
    result = {}
    for item in [*old, *new]:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str) or not item["id"]:
            raise ValueError("invalid record")
        key = item["id"]
        if key not in result or _revision(item) >= _revision(result[key]):
            result[key] = item
    return sorted(result.values(), key=lambda x: (str(x.get("time", x.get("startedAt", ""))), x["id"]))


def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _completion(value):
    if value is None:
        return None
    if not isinstance(value, dict) or not isinstance(value.get("completed"), bool) or not _number(value.get("updated_at_ms")) or value["updated_at_ms"] < 0:
        raise ValueError("invalid completion")
    return {"completed": value["completed"], "updated_at_ms": value["updated_at_ms"]}


def _latest_completion(old, new):
    old, new = _completion(old), _completion(new)
    if old is None:
        return new
    if new is None or old["updated_at_ms"] > new["updated_at_ms"]:
        return old
    return new


def read_completion(directory):
    path = Path(directory) / "完成状态.json"
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("invalid completion data")
    return {_date_key(day): _completion(value) for day, value in data.items()}


def _atomic_write(directory, path, content):
    fd, temp = tempfile.mkstemp(prefix=".ca-data-", suffix=".tmp", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as out:
            out.write(content)
            out.flush()
            os.fsync(out.fileno())
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def write_completion(directory, states):
    directory = Path(directory)
    checked = {_date_key(day): _completion(value) for day, value in states.items()}
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "完成状态.json"
    content = json.dumps(checked, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False) + "\n"
    if not path.exists() or path.read_text(encoding="utf-8") != content:
        _atomic_write(directory, path, content)


def merge_day(old, incoming):
    day = _date_key(incoming.get("date"))
    if old and (old.get("date") != day or old.get("schema_version") != 1):
        raise ValueError("existing data format mismatch")
    completion = _latest_completion((old or {}).get("completion"), incoming.get("completion"))
    sessions = _merge_records((old or {}).get("sessions", []), incoming.get("sessions", []))
    plans = _merge_records((old or {}).get("workout_summaries", []), incoming.get("workout_summaries", []))
    best = None
    for item in sessions:
        a = item.get("analysis") or {}
        value, duration = a.get("valid_max_kgf"), a.get("valid_hold_seconds")
        if not item.get("demo") and not a.get("invalid") and _number(value) and _number(duration):
            if best is None or (value, duration) > best:
                best = (value, duration)
    above = observed = 0
    for item in plans:
        d = (item.get("days") or {}).get(day) or {}
        if _number(d.get("aboveMs")) and d["aboveMs"] >= 0:
            above += d["aboveMs"]
        if _number(d.get("observedMs")) and d["observedMs"] >= 0:
            observed += d["observedMs"]
    return {"schema_version": 1, "date": day, "force_unit": "kgf", "curve_time_unit": "ms", "curve_point_format": "[elapsed_ms, force_kgf]; null force means sample gap", "completion": completion, "daily_summary": {"valid_max_kgf": best[0] if best else None, "valid_hold_seconds": best[1] if best else None, "target_reached_seconds": above / 1000 if observed else None, "target_observed_seconds": observed / 1000 if observed else None, "session_count": len(sessions), "real_session_count": sum(not x.get("demo") for x in sessions)}, "sessions": sessions, "workout_summaries": plans}


def write_days(directory, days):
    directory = Path(directory)
    if not isinstance(days, list) or len(days) > 5000:
        raise ValueError("invalid days")
    validated = []
    states = read_completion(directory)
    seen = set()
    for item in days:
        if not isinstance(item, dict) or not isinstance(item.get("sessions"), list) or not isinstance(item.get("workout_summaries"), list):
            raise ValueError("invalid day")
        day = _date_key(item.get("date"))
        if day in seen:
            raise ValueError("duplicate date")
        seen.add(day)
        path = directory / (day + ".json")
        old = json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
        state = _latest_completion(_latest_completion(states.get(day), (old or {}).get("completion")), item.get("completion"))
        if state is not None:
            states[day] = state
        item = {**item, "completion": state}
        content = json.dumps(merge_day(old, item), ensure_ascii=False, indent=2, allow_nan=False) + "\n"
        validated.append((path, content))
    directory.mkdir(parents=True, exist_ok=True)
    for path, content in validated:
        if path.exists() and path.read_text(encoding="utf-8") == content:
            continue
        _atomic_write(directory, path, content)
    if states:
        write_completion(directory, states)
    return len(validated)


def start_data_sync(directory):
    directory = Path(directory).resolve()
    directory.mkdir(parents=True, exist_ok=True)
    guide = directory / "数据格式说明.md"
    try:
        with guide.open("x", encoding="utf-8") as file:
            file.write(FORMAT_GUIDE)
    except FileExistsError:
        pass
    completion = read_completion(directory)
    token = secrets.token_urlsafe(32)
    lock = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def cors(self):
            self.send_header("Access-Control-Allow-Origin", "null")
            self.send_header("Vary", "Origin")
            self.send_header("Access-Control-Allow-Methods", "POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type, X-CA-Token")
            self.send_header("Access-Control-Allow-Private-Network", "true")
            self.send_header("Cache-Control", "no-store")

        def respond(self, code, data):
            body = json.dumps(data, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.cors()
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_OPTIONS(self):
            if self.path != "/sync" or self.headers.get("Origin") != "null":
                self.respond(403, {"error": "forbidden"})
                return
            self.send_response(204)
            self.cors()
            self.send_header("Content-Length", "0")
            self.end_headers()

        def do_POST(self):
            if self.path != "/sync" or self.headers.get("Origin") != "null" or not hmac.compare_digest(self.headers.get("X-CA-Token", ""), token):
                try:
                    size = int(self.headers.get("Content-Length", "0"))
                    if 0 < size <= 65536:
                        self.connection.settimeout(1)
                        self.rfile.read(size)
                except (ValueError, OSError):
                    pass
                self.respond(403, {"error": "forbidden"})
                return
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if size <= 0 or size > MAX_BODY:
                    raise ValueError("invalid body size")
                payload = json.loads(self.rfile.read(size).decode("utf-8"))
                with lock:
                    count = write_days(directory, payload.get("days"))
                self.respond(200, {"ok": True, "days": count})
            except (ValueError, TypeError, AttributeError, OSError, UnicodeError, json.JSONDecodeError):
                self.respond(400, {"error": "data could not be saved"})

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, {"url": "http://127.0.0.1:%d/sync" % server.server_port, "token": token, "path": str(directory), "completion": completion}
