"""Single-job runner. Production execution belongs ONLY in its isolated container.

The web process communicates through a small file queue, not a Docker socket.
The worker is root with only SETUID/SETGID/KILL capabilities; submitted code and
the compiler run as nobody with a clean environment and resource limits.
"""

import argparse
import json
import math
import os
from pathlib import Path
import re
import resource
import signal
import subprocess
import tempfile
import time
import traceback

from .curriculum import BY_ID, CPP_CONTEXT, PY_CONTEXT


MAX_CODE = 30000
ID = re.compile(r"^[a-f0-9]{32}$")


def atomic_json(path, value):
    path = Path(path)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, allow_nan=False))
    temporary.chmod(0o640)
    temporary.replace(path)


def build_source(job):
    item = BY_ID[job["lesson"]]
    language = job["language"]
    code = job["code"]
    if language not in ("cpp", "python") or not isinstance(code, str) or len(code.encode()) > MAX_CODE:
        raise ValueError("Unsupported language or oversized source")
    if item.get("kind") == "sandbox":
        return (CPP_CONTEXT if language == "cpp" else PY_CONTEXT) + "\n" + code
    if language == "cpp":
        checks = []
        for index, case in enumerate(item["cases"]):
            expected = json.dumps(case["expected"])
            if isinstance(case["expected"], bool):
                expected = expected.lower()
            checks.append(f"""
    try {{ fw_check(({case['cpp']}), ({expected}), {index}); }}
    catch (const std::exception& e) {{ std::cout << "__FW_CASE__|{index}|0|exception: " << e.what() << "\\n"; }}
    catch (...) {{ std::cout << "__FW_CASE__|{index}|0|unknown exception\\n"; }}
""")
        preview = ""
        values = job.get("segments", [])[:20000]
        if item["id"] == "trail-distance" and values:
            preview = 'std::cout << "__FW_PREVIEW__" << std::setprecision(14) << total_distance({' + ",".join(map(str, values)) + '}) << "\\n";'
        elif item["id"] == "miles" and values:
            preview = f'std::cout << "__FW_PREVIEW__" << std::setprecision(14) << to_miles({sum(values)}) << "\\n";'
        preview += live_source(job, "cpp")
        helper = r"""
template<class A, class B> void fw_check(const A& actual, const B& expected, int index) {
    bool equal;
    if constexpr (std::is_arithmetic_v<A> && std::is_arithmetic_v<B>) {
        equal = std::isfinite(double(actual)) &&
            std::abs(double(actual) - double(expected)) <= 1e-6 * std::max(1.0, std::abs(double(expected)));
    } else { equal = (actual == expected); }
    std::cout << "__FW_CASE__|" << index << "|" << (equal ? 1 : 0) << "|" << actual << "\n";
}
"""
        return CPP_CONTEXT + "\n" + code + "\n" + helper + "\nint main() {\n" + "".join(checks) + preview + "\n}\n"
    checks = []
    for index, case in enumerate(item["cases"]):
        checks.append(f"""
try:
    _actual = ({case['python']})
    _expected = {case['expected']!r}
    if isinstance(_actual, (float, int)) and isinstance(_expected, (float, int)):
        _ok = math.isclose(_actual, _expected, rel_tol=1e-6, abs_tol=1e-6)
    else:
        _ok = _actual == _expected
    print('__FW_CASE__|{index}|' + ('1' if _ok else '0') + '|' + str(_actual))
except Exception as _error:
    print('__FW_CASE__|{index}|0|' + type(_error).__name__ + ': ' + str(_error))
""")
    preview = ""
    values = job.get("segments", [])[:20000]
    if item["id"] == "trail-distance" and values:
        preview = f"\nprint('__FW_PREVIEW__' + str(total_distance({values!r})))\n"
    elif item["id"] == "miles" and values:
        preview = f"\nprint('__FW_PREVIEW__' + str(to_miles({sum(values)!r})))\n"
    return PY_CONTEXT + "\n" + code + "\n" + "".join(checks) + preview + live_source(job, "python")


def live_source(job, language):
    """Evaluate authored adapters against real data, never learner-supplied harnesses."""
    live = job.get("live", {})
    id = job["lesson"]
    if not live:
        return ""
    catalog = live.get("catalog", [])
    expression = None
    if id == "trail-filter":
        values = [t["km"] for t in catalog]
        expression = f"count_trails({{{','.join(map(str, values))}}},5)" if language == "cpp" else f"count_trails({values!r},5)"
    elif id == "elevation":
        parts = live.get("elevation_parts", [live["elevations"]])
        if language == "cpp":
            expression = " + ".join("elevation_gain({" + ",".join(map(str, part)) + "})" for part in parts)
        else:
            expression = " + ".join(f"elevation_gain({part!r})" for part in parts)
    elif id == "weather-window":
        rain = live["rain"]
        expression = f"first_window({{{','.join(map(str, rain))}}},30)" if language == "cpp" else f"first_window({rain!r},30)"
    elif id == "export-name":
        name = live.get("selected_name", "My Acadia hike")
        expression = f"export_name({json.dumps(name)})"
        if language == "cpp":
            return '\nstd::cout << "__FW_LIVE__" << std::quoted(' + expression + ') << "\\n";\n'
    elif id == "my-trail-finder":
        if language == "cpp":
            values = ",".join("{" + json.dumps(t["name"], ensure_ascii=False) + "," + str(t["km"]) + "}" for t in catalog)
            return '\nfor (auto fw_name : recommend_trails({' + values + '},5)) std::cout << "__FW_NAME__" << std::quoted(fw_name) << "\\n";\n'
        values = ",".join(f"Trail({t['name']!r},{t['km']!r})" for t in catalog)
        return f'\nimport json as _fw_json\nprint("__FW_NAMES__" + _fw_json.dumps(recommend_trails([{values}],5)))\n'
    if expression is not None:
        return ('\nstd::cout << "__FW_LIVE__" << (' + expression + ') << "\\n";\n' if language == "cpp"
                else '\nimport json as _fw_json\nprint("__FW_LIVE__" + _fw_json.dumps(' + expression + '))\n')
    return ""


def _limits(compile_stage, container):
    def apply():
        os.setsid()
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        resource.setrlimit(resource.RLIMIT_NOFILE, (64, 64))
        memory = (1024 if compile_stage else 256) * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_AS, (memory, memory))
        resource.setrlimit(resource.RLIMIT_CPU, (12 if compile_stage else 2, 13 if compile_stage else 3))
        size = (16 * 1024 * 1024) if compile_stage else (128 * 1024)
        resource.setrlimit(resource.RLIMIT_FSIZE, (size, size))
        if container and os.getuid() == 0:
            os.setgroups([])
            os.setgid(65534)
            os.setuid(65534)
            resource.setrlimit(resource.RLIMIT_NPROC, (16, 16))
    return apply


def _clean_children(container):
    """A child cannot evade cleanup by putting itself in a new process group."""
    if not container or os.getuid() != 0:
        return
    for process in Path("/proc").iterdir():
        if process.name.isdigit():
            try:
                if process.stat().st_uid == 65534:
                    os.kill(int(process.name), signal.SIGKILL)
            except (OSError, ProcessLookupError):
                pass


def stage(command, work, compile_stage, container, cancelled):
    log = work / ("compile.log" if compile_stage else "run.log")
    with log.open("wb") as output:
        proc = subprocess.Popen(
            command, cwd=work, stdin=subprocess.DEVNULL, stdout=output,
            stderr=subprocess.STDOUT,
            env={"PATH": "/usr/bin:/bin", "HOME": "/tmp", "LANG": "C.UTF-8"},
            preexec_fn=_limits(compile_stage, container),
        )
        deadline = time.monotonic() + (20 if compile_stage else 4)
        state = None
        while proc.poll() is None:
            if cancelled():
                state = "cancelled"
            elif time.monotonic() >= deadline:
                state = "timeout"
            if state:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                break
            time.sleep(0.05)
        proc.wait()
    _clean_children(container)
    text = log.read_bytes()[:16000].decode("utf-8", errors="replace")
    if log.stat().st_size > 16000:
        text += "\n[Output truncated to protect your workspace.]"
    return state or ("ok" if proc.returncode == 0 else "timeout" if proc.returncode == -signal.SIGXCPU else "error"), text


def execute(job, *, allow_host=False, cancelled=lambda: False):
    container = os.environ.get("FIELDWORK_RUNNER_CONTAINER") == "1"
    if not container and not allow_host:
        raise RuntimeError("Refusing to execute learner code outside the runner container")
    if job.get("lesson") not in BY_ID:
        raise ValueError("Unknown lesson")
    source = build_source(job)
    item = BY_ID[job["lesson"]]
    with tempfile.TemporaryDirectory(prefix="fieldwork-") as directory:
        work = Path(directory)
        if container and os.getuid() == 0:
            os.chown(work, 65534, 65534)
        work.chmod(0o755)
        language = job["language"]
        path = work / ("lesson.cpp" if language == "cpp" else "lesson.py")
        path.write_text(source)
        path.chmod(0o644)
        if language == "cpp":
            state, output = stage(
                ["/usr/bin/g++", "-std=c++20", "-O0", "-Wall", "-Wextra", "-pedantic",
                 "-fmax-errors=4", "-fdiagnostics-color=never", str(path), "-o", str(work / "lesson")],
                work, True, container, cancelled,
            )
            if state != "ok":
                return {"status": state if state in ("timeout", "cancelled") else "compile_error",
                        "output": output, "cases": [], "message": "Your working checkpoint is unchanged."}
            command = [str(work / "lesson")]
        else:
            command = ["/usr/bin/python3", "-I", "-B", str(path)]
        state, output = stage(command, work, False, container, cancelled)
        if item.get("kind") == "sandbox":
            return {"status": state if state in ("timeout", "cancelled") else ("experiment" if state == "ok" else "failed"),
                    "output": output, "cases": [],
                    "message": "Experiment complete. No checks or grades—just something to investigate."}
        cases = []
        for index, test in enumerate(item["cases"]):
            prefix = f"__FW_CASE__|{index}|"
            line = next((line[len(prefix):] for line in output.splitlines() if line.startswith(prefix)), "")
            passed, _, actual = line.partition("|")
            cases.append({"label": test["label"], "passed": passed == "1",
                          "actual": actual[:300] if line else "No result",
                          "expected": test["expected"]})
        preview = None
        for line in output.splitlines():
            if line.startswith("__FW_PREVIEW__"):
                try:
                    candidate = float(line.removeprefix("__FW_PREVIEW__"))
                    if math.isfinite(candidate) and 0 <= candidate < 100000:
                        preview = candidate
                except ValueError:
                    pass
        clean_output = "\n".join(line for line in output.splitlines() if not line.startswith("__FW_"))
        live_value = None
        names = []
        for line in output.splitlines():
            try:
                if line.startswith("__FW_LIVE__"):
                    live_value = json.loads(line.removeprefix("__FW_LIVE__"))
                elif line.startswith("__FW_NAME__"):
                    names.append(json.loads(line.removeprefix("__FW_NAME__")))
                elif line.startswith("__FW_NAMES__"):
                    names = json.loads(line.removeprefix("__FW_NAMES__"))
            except (ValueError, TypeError):
                pass
        if job["lesson"] == "my-trail-finder":
            allowed = {t["name"] for t in job.get("live", {}).get("catalog", [])}
            live_value = [n for n in names if isinstance(n, str) and n in allowed]
        if job["lesson"] in ("trail-filter", "elevation", "weather-window"):
            if type(live_value) not in (int, float) or not math.isfinite(live_value) or abs(live_value) > 1e9:
                live_value = None
        elif job["lesson"] == "export-name":
            if not isinstance(live_value, str) or len(live_value) > 300:
                live_value = None
        elif job["lesson"] != "my-trail-finder":
            live_value = None
        status = state if state in ("timeout", "cancelled") else (
            "passed" if state == "ok" and all(c["passed"] for c in cases) else "failed")
        live = job.get("live", {})
        source = (live.get("elevation_source") if job["lesson"] == "elevation" else
                  live.get("rain_source") if job["lesson"] == "weather-window" else "Real NPS / imported trail geometry")
        return {"status": status, "output": clean_output, "cases": cases, "preview": preview,
                "feature_preview": {"value": live_value, "source": source, "rain_times": live.get("rain_times", [])},
                "message": "Checkpoint saved. Optional exploration can wait." if status == "passed"
                else "This is an experiment, not a grade. Your last working checkpoint is safe."}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--jobs", default="/jobs")
    args = parser.parse_args()
    if os.environ.get("FIELDWORK_RUNNER_CONTAINER") != "1" or not Path("/.dockerenv").exists():
        raise SystemExit("Start the isolated runner with Docker Compose, not on your host.")
    os.umask(0o027)
    root = Path(args.jobs)
    stopping = False
    def request_stop(*_):
        nonlocal stopping
        stopping = True
    signal.signal(signal.SIGTERM, request_stop)
    last_heartbeat = 0
    while not stopping:
        if time.monotonic() - last_heartbeat > 3:
            atomic_json(root / "heartbeat.json", {"time": time.time()})
            last_heartbeat = time.monotonic()
        for path in sorted((root / "in").glob("*.json")):
            id = path.stem
            if not ID.fullmatch(id):
                continue
            destination = root / "out" / f"{id}.json"
            cancel = root / "cancel" / id
            if not destination.exists():
                try:
                    if path.stat().st_size > 2_000_000:
                        raise ValueError("Job input is too large")
                    job = json.loads(path.read_text())
                    result = execute(job, cancelled=lambda: cancel.exists() or stopping)
                except Exception:
                    traceback.print_exc()
                    result = {"status": "error", "cases": [], "output": "Runner could not process this job. Please retry."}
                atomic_json(destination, result)
            path.unlink(missing_ok=True)
            cancel.unlink(missing_ok=True)
            if stopping:
                break
        time.sleep(0.15)
    atomic_json(root / "heartbeat.json", {"time": 0})


if __name__ == "__main__":
    main()
