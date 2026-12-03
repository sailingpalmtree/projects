"""Run INSIDE the restricted runner, never on the host.

docker compose run --rm --no-deps -T runner python3 - < tests/runner_checks.py
"""

import json

from acadia_trail_lab.curriculum import LESSONS, SANDBOX
from acadia_trail_lab.runner import execute


failures = []
count = 0
live = {
    "catalog": [{"name": "Ocean", "km": 3}, {"name": "Ridge", "km": 8}],
    "selected_name": "My Acadia hike",
    "elevations": [10, 30, 20, 35], "elevation_source": "Labeled practice readings",
    "rain": [80, 60, 20, 10], "rain_source": "Labeled practice forecast",
}


def check(label, job, expected):
    global count
    result = execute(job)
    count += 1
    print(f"{label}: {result['status']}", flush=True)
    if result["status"] != expected:
        failures.append((label, result))
    return result


for item in LESSONS:
    for language in ("cpp", "python"):
        result = check(
            f"{item['id']} / {language}",
            {"lesson": item["id"], "language": language, "code": item["solution"][language],
             "segments": [.4, .7, .3], "live": live},
            "passed",
        )
        if item["id"] == "my-trail-finder" and result.get("feature_preview", {}).get("value") != ["Ocean"]:
            failures.append(("Capstone did not publish actual names", result))

for language in ("cpp", "python"):
    check("Open sandbox / " + language, {
        "lesson": "sandbox", "language": language, "code": SANDBOX["starter"][language],
    }, "experiment")

security_code = r'''
import os
import pathlib
import socket
assert os.geteuid() == 65534
assert 'OPENAI_API_KEY' not in os.environ
assert not pathlib.Path('/data').exists()
assert not pathlib.Path('/var/run/docker.sock').exists()
try:
    list(pathlib.Path('/jobs/in').iterdir())
    raise AssertionError('Learner could read the queue')
except PermissionError:
    pass
try:
    pathlib.Path('/opt/fieldwork/tampered').write_text('bad')
    raise AssertionError('Writable application root')
except OSError:
    pass
try:
    socket.create_connection(('1.1.1.1',443),timeout=0.3)
    raise AssertionError('Learner has external network access')
except OSError:
    pass
def total_distance(segments):
    return sum(segments)
'''
check("UID, credentials, filesystem, queue and network isolation", {
    "lesson": "trail-distance", "language": "python", "code": security_code,
}, "passed")
check("C++ compiler error", {
    "lesson": "miles", "language": "cpp", "code": "double to_miles(double x) { return x / ; }",
}, "compile_error")
check("Infinite loop is bounded", {
    "lesson": "miles", "language": "python", "code": "def to_miles(x):\n    while True:\n        pass",
}, "timeout")
cancelled = execute({
    "lesson": "miles", "language": "python", "code": "import time\ntime.sleep(30)\ndef to_miles(x): return x",
}, cancelled=lambda: True)
count += 1
if cancelled["status"] != "cancelled":
    failures.append(("Cancellation", cancelled))
check("Output flooding is bounded", {
    "lesson": "miles", "language": "python", "code": "while True: print('x'*1000)",
}, "failed")
malformed = check("Malformed learner preview cannot break the result protocol", {
    "lesson": "elevation", "language": "python",
    "code": "def elevation_gain(e):\n    return [float('nan')]\n", "live": live,
}, "failed")
json.dumps(malformed, allow_nan=False)
print(json.dumps({"checks": count, "failures": failures}, indent=2), flush=True)
raise SystemExit(bool(failures))
