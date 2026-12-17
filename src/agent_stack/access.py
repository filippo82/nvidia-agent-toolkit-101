"""The helper only invokes native OpenShell operations and maintains an API tunnel."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

RUNTIME = Path(os.environ.get("AGENT_STACK_NC_DIR", ".runtime/nemoclaw/unconfigured")).resolve()
ROOT = RUNTIME.parents[2]


def config() -> dict:
    return json.loads((RUNTIME / "config.json").read_text())


def shell(*args: str, capture: bool = False, check: bool = True) -> subprocess.CompletedProcess:
    from agent_stack.nemoclaw import osh

    prefix = osh(RUNTIME)
    return subprocess.run(
        [*prefix, *args], check=check, text=True, stdout=subprocess.PIPE if capture else None
    )


def sandbox_exec(code: str, *args: str, capture: bool = True) -> str:
    name = config()["hermes"]["sandbox_name"]
    from agent_stack.nemoclaw import HOME

    runtime_id = (RUNTIME / "runtime-id").read_text().strip()
    if not re.fullmatch(r"[a-zA-Z0-9_-]+", runtime_id):
        raise ValueError("Invalid Fabric runtime identity")
    code = f"TRACE_RUNTIME={runtime_id!r}\nHERMES_HOME={HOME!r}\n" + code
    return (
        shell(
            "sandbox",
            "exec",
            "--name",
            name,
            "--",
            "/opt/fabric/bin/python",
            "-I",
            "-c",
            code,
            *args,
            capture=capture,
        ).stdout
        or ""
    )


def wait_url(url: str, seconds: int = 180) -> None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2) as response:
                if response.status == 200:
                    return
        except (OSError, urllib.error.URLError):
            pass
        time.sleep(1)
    raise RuntimeError(f"Timed out waiting for {url}; inspect the access and gateway logs")


def require_idle() -> None:
    port = config()["hermes"]["api_port"]
    request = urllib.request.Request(
        f"http://127.0.0.1:{port}/health/detailed",
        headers={"Authorization": "Bearer " + os.environ["HERMES_API_KEY"]},
    )
    with urllib.request.urlopen(request, timeout=10) as response:
        health = json.load(response)
    try:
        live = json.loads(
            sandbox_exec(
                """
import json, sys
from pathlib import Path
sys.path.insert(0, '/opt/hermes')
from gateway.control_socket import query_gateway_control
identity = json.loads(Path('/sandbox/config/process.json').read_text())
home = Path(globals().get('HERMES_HOME','/sandbox/.hermes'))
result = query_gateway_control(home, 'active-work', timeout=8)
result = result if isinstance(result, dict) else {}
work = result.get('active_work')
print(json.dumps({'pid': result.get('pid'), 'expected_pid': identity.get('pid'),
                  'active_agents': result.get('active_agents'),
                  'work_count': len(work) if isinstance(work, list) else None}))
""",
            )
        )
    except (ValueError, subprocess.CalledProcessError) as error:
        raise RuntimeError(
            "Cannot verify native live work; inspect Hermes before evaluation"
        ) from error
    if not isinstance(live, dict):
        raise RuntimeError("Cannot verify native live work; inspect Hermes before evaluation")
    pid = live.get("pid")
    identity_matches = (
        type(pid) is int
        and pid > 0
        and pid == live.get("expected_pid")
        and pid == health.get("pid")
    )
    # The pinned detailed-health response reads active_agents from gateway_state.json.
    # Its platform heartbeat can refresh the timestamp without refreshing that count.
    # Ask the running gateway instead; active_work also includes live delegations.
    if (
        health.get("status") != "ok"
        or health.get("api_server", {}).get("active_runs") != 0
        or not identity_matches
        or type(live.get("active_agents")) is not int
        or live["active_agents"] != 0
        or type(live.get("work_count")) is not int
        or live.get("work_count") != 0
    ):
        raise RuntimeError(
            "Hermes is busy or not ready "
            f"(health={health.get('status')!r}, live_active_agents={live.get('active_agents')!r}, "
            f"live_work={live.get('work_count')!r}, identity_matches={identity_matches}, "
            f"active_api_runs={health.get('api_server', {}).get('active_runs')!r}); "
            "finish interactive work or inspect unfinished requests before evaluation"
        )


def prepare(*, campaign: bool = False) -> None:
    """Return an accounting boundary; only reset the dedicated evaluation directory."""
    require_idle()
    print(
        sandbox_exec("""
import json, shutil
from pathlib import Path
work = Path('/sandbox/work/evaluation')
if work.exists(): shutil.rmtree(work)
work.mkdir(parents=True)
p = Path('/sandbox/traces/atof') / globals().get('TRACE_RUNTIME','') / 'events.jsonl'
aux = Path('/sandbox/traces/auxiliary-usage.jsonl')
identity = json.loads(Path('/sandbox/config/process.json').read_text())
ready = {}
if aux.exists():
    for line in aux.read_text().splitlines():
        try:
            row = json.loads(line)
            if (row.get('event') == 'ready' and row.get('pid') == identity['pid']
                    and row.get('timestamp', 0) >= identity['started_at']):
                ready = {'ready': True, 'boot_id': row['boot_id'],
                         'turn_status': row.get('turn_status', False)}
        except (ValueError, KeyError):
            pass
print(json.dumps({'offset': p.stat().st_size if p.exists() else 0, 'identity': identity,
                  'auxiliary_offset': aux.stat().st_size if aux.exists() else 0,
                  'capture': ready}))
""").strip()
    )


def snapshot(case: Path, offset: int, state: dict | None = None) -> None:
    case = case.resolve()
    if not case.is_relative_to((ROOT / "artifacts").resolve()):
        raise ValueError("Trace destination must be under artifacts/")
    case.mkdir(parents=True, exist_ok=True)
    state = state or {}
    requests = case / "requests.jsonl"
    sessions = sorted(
        {
            row["session_id"]
            for line in (requests.read_text().splitlines() if requests.exists() else [])
            if (row := json.loads(line)).get("session_id")
        }
    )
    capture = sandbox_exec(
        """
import json, sys, time, tarfile
from pathlib import Path
source = Path('/sandbox/traces/atof') / globals().get('TRACE_RUNTIME','') / 'events.jsonl'
aux = Path('/sandbox/traces/auxiliary-usage.jsonl')
state, sessions = json.loads(sys.argv[2]), set(json.loads(sys.argv[3]))
capture = state.get('capture', {})
deadline = time.monotonic() + 5
settled = False
while time.monotonic() < deadline:
    rows = []
    payload = aux.read_bytes()[state.get('auxiliary_offset', 0):] if aux.exists() else b''
    for line in payload.decode().splitlines():
        try:
            row = json.loads(line)
            if row.get('boot_id') == capture.get('boot_id'): rows.append(row)
        except ValueError:
            pass
    ended = {r.get('session_id') for r in rows if r.get('event') == 'session_end'}
    if sessions and sessions <= ended:
        settled = True
        break
    time.sleep(0.1)
capture['settled'] = settled
last = -1
for _ in range(20):
    size = source.stat().st_size if source.exists() else 0
    if size == last: break
    last = size
    time.sleep(0.25)
Path('/sandbox/export').mkdir(exist_ok=True)
payload = source.read_bytes()[int(sys.argv[1]):] if source.exists() else b''
Path('/sandbox/export/events.jsonl').write_bytes(payload)
payload = aux.read_bytes()[state.get('auxiliary_offset', 0):] if aux.exists() else b''
Path('/sandbox/export/auxiliary-usage.jsonl').write_bytes(payload)
with tarfile.open(Path('/sandbox/export/atif.tar.gz'), 'w:gz') as archive:
    atif = Path('/sandbox/traces/atif') / globals().get('TRACE_RUNTIME','')
    if state.get('campaign'):
        for session in sessions:
            path = atif / ('trajectory-' + session + '.json')
            if path.is_file(): archive.add(path, arcname='atif/' + path.name)
    elif atif.exists(): archive.add(atif, arcname='atif')
print(json.dumps(capture))
""",
        str(offset),
        json.dumps(state),
        json.dumps(sessions),
    )
    (case / "capture.json").write_text(json.dumps(json.loads(capture)) + "\n")
    name = config()["hermes"]["sandbox_name"]
    for file in ("events.jsonl", "auxiliary-usage.jsonl", "atif.tar.gz"):
        shell("sandbox", "download", name, f"/sandbox/export/{file}", str(case / file))


def network_denial_observed(logs: str, since: float) -> bool:
    """Require a fresh, explicit OpenShell refusal for this probe's binary and endpoint."""
    for line in logs.splitlines():
        timestamp = re.match(r"^\[(\d+(?:\.\d+)?)\]", line)
        if (
            timestamp
            and float(timestamp[1]) >= since
            and "NET:OPEN" in line
            and "DENIED /usr/bin/curl(" in line
            and "-> example.com:443 " in line
            and "reason:transparent_tcp_policy_denied" in line
        ):
            return True
    return False


def workspace(action: str, case: Path) -> None:
    case = case.resolve()
    if not case.is_relative_to((ROOT / "artifacts").resolve()):
        raise ValueError("Case directory escapes artifacts")
    task = json.loads((case / "workspace.json").read_text())
    if action == "fixtures":
        sandbox_exec(
            """
import json, sys
from pathlib import Path
root = Path('/sandbox/work/evaluation').resolve()
for name, text in json.loads(sys.argv[1]).items():
    path = (root / name).resolve()
    if not path.is_relative_to(root): raise ValueError('Invalid fixture path')
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding='utf-8')
""",
            json.dumps(task["files"]),
        )
    else:
        sandbox_exec(
            """
import json, sys, tarfile
from pathlib import Path
root = Path('/sandbox/work/evaluation').resolve()
total = 0
with tarfile.open('/sandbox/export/workspace.tar.gz', 'w:gz') as archive:
    for name in json.loads(sys.argv[1]):
        path = root / name
        if (not path.resolve().is_relative_to(root) or path.is_symlink()
                or not path.is_file()): continue
        total += path.stat().st_size
        if total > 16 * 1024 * 1024: raise ValueError('Output files exceed grading limit')
        archive.add(path, arcname=name, recursive=False)
""",
            json.dumps(task["outputs"]),
        )
        shell(
            "sandbox",
            "download",
            config()["hermes"]["sandbox_name"],
            "/sandbox/export/workspace.tar.gz",
            str(case / "workspace.tar.gz"),
        )


def check_denied_network(name: str) -> str:
    started = time.time()
    probe = json.loads(
        sandbox_exec("""
import json, subprocess
p = subprocess.run(
    ['curl', '-sS', '--fail', '--max-time', '10', '-i', 'https://example.com'],
    capture_output=True, text=True)
print(json.dumps({'returncode': p.returncode, 'output': (p.stdout + p.stderr)[:500]}))
""")
    )
    if probe["returncode"] == 0:
        raise RuntimeError("Unapproved endpoint example.com was reachable")
    # Transparent enforcement can reject TCP before an HTTP 403 is possible.
    # A connection failure alone is insufficient: require the supervisor's audit event.
    for _ in range(10):
        logs = shell(
            "logs",
            name,
            "--source",
            "sandbox",
            "--since",
            "30s",
            "-n",
            "200",
            "--color",
            "never",
            capture=True,
        ).stdout
        if network_denial_observed(logs, started):
            return "Blocked unapproved endpoint with fresh OpenShell policy-denial evidence"
        time.sleep(0.25)
    raise RuntimeError("No fresh OpenShell policy-denial evidence: " + probe["output"])


def smoke_trace_evidence(offset: str, route: str) -> dict:
    # Read only the current request's evidence. Older sessions may contain an
    # incomplete record, and the host only needs the results of these checks.
    return json.loads(
        sandbox_exec(
            """
import json, sys
from pathlib import Path

offset = int(sys.argv[1])
route = sys.argv[2]
route_seen = decision_seen = False
invalid = 0
path = Path('/sandbox/traces/atof') / globals().get('TRACE_RUNTIME','') / 'events.jsonl'
if path.is_file():
    with path.open('rb') as trace:
        trace.seek(offset)
        for line in trace:
            if not line.strip(): continue
            try:
                event = json.loads(line)
            except (ValueError, UnicodeError):
                invalid += 1
                continue
            if not isinstance(event, dict):
                invalid += 1
                continue
            profile = event.get('category_profile') or {}
            request = profile.get('annotated_request') or {}
            route_seen |= request.get('model', profile.get('model_name')) == route
            decision_seen |= event.get('name') == 'switchyard.routing.decision'
print(json.dumps({'route_seen': route_seen, 'decision_seen': decision_seen,
                  'invalid': invalid}))
""",
            offset,
            route,
        )
    )


def smoke() -> None:
    cfg = config()
    base = f"http://127.0.0.1:{cfg['hermes']['api_port']}"
    wait_url(base + "/health")
    before = json.loads(
        sandbox_exec(
            "from pathlib import Path; print(Path('/sandbox/config/process.json').read_text())"
        )
    )
    for alias, route in cfg["evaluation"]["conditions"].items():
        offset = sandbox_exec(
            "from pathlib import Path; "
            "p=Path('/sandbox/traces/atof') / globals().get('TRACE_RUNTIME','') / 'events.jsonl'; "
            "print(p.stat().st_size if p.exists() else 0); "
            "Path('/sandbox/work/smoke.txt').unlink(missing_ok=True)"
        ).strip()
        body = {
            "model": alias,
            "input": "Use your terminal to write exactly TOOLKIT_OK into "
            "/sandbox/work/smoke.txt. Then reply with OK.",
            "stream": False,
        }
        request = urllib.request.Request(
            base + "/v1/responses",
            data=json.dumps(body).encode(),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {os.environ['HERMES_API_KEY']}",
            },
        )
        with urllib.request.urlopen(
            request, timeout=cfg["evaluation"]["timeout_seconds"]
        ) as response:
            payload = json.load(response)
        if payload.get("status") != "completed":
            detail = payload.get("error") or payload.get("incomplete_details") or {}
            if isinstance(detail, dict):
                detail = detail.get("message") or detail.get("reason") or detail.get("code")
            raise RuntimeError(
                f"Hermes {alias} did not complete (status={payload.get('status')}): "
                f"{detail or 'inspect the access service logs'}"
            )
        sandbox_exec(
            "from pathlib import Path; "
            "assert Path('/sandbox/work/smoke.txt').read_text().strip() == 'TOOLKIT_OK'"
        )
        evidence = smoke_trace_evidence(offset, route)
        if evidence["invalid"]:
            raise RuntimeError(f"Malformed ATOF trace records during the Hermes {alias} request")
        if not evidence["route_seen"]:
            raise RuntimeError(f"Requested Switchyard route was not observed for {alias}")
        if alias == "routed" and not evidence["decision_seen"]:
            raise RuntimeError(
                "No Switchyard routing decision exported for the current routed request"
            )
    denied = check_denied_network(cfg["hermes"]["sandbox_name"])
    after = json.loads(
        sandbox_exec(
            "from pathlib import Path; print(Path('/sandbox/config/process.json').read_text())"
        )
    )
    if before != after:
        raise RuntimeError("Hermes process changed during the smoke test")
    require_idle()
    print(denied.strip())
    print("Sandboxed tools, two API aliases, routing telemetry and stable Hermes process verified.")


def managed_ready():
    cfg = config()
    api = f"http://127.0.0.1:{cfg['hermes']['api_port']}"

    def get(path):
        request = urllib.request.Request(
            api + path, headers={"Authorization": "Bearer " + os.environ["HERMES_API_KEY"]}
        )
        with urllib.request.urlopen(request, timeout=10) as response:
            return json.load(response)

    health = get("/health/detailed")
    models = {m["id"] for m in get("/v1/models")["data"]}
    if not set(cfg["evaluation"]["conditions"]) <= models:
        raise RuntimeError("Missing Hermes model aliases")
    sandbox_exec(
        """
import json,sys,tomllib
from pathlib import Path
pid=int(sys.argv[1])
stamp=json.loads(Path('/opt/hermes/install-stamp.json').read_text())
if stamp['commit']!=sys.argv[2]:
    raise RuntimeError('Installed Hermes revision does not match the configured commit')
rows=Path('/sandbox/traces/auxiliary-usage.jsonl').read_text().splitlines()
ready=next(json.loads(line) for line in reversed(rows) if json.loads(line).get('pid')==pid)
runtime=json.loads(Path('/sandbox/traces/api-runtime.json').read_text())
if runtime['pid']!=pid or runtime['routes']!=json.loads(sys.argv[3]):
    raise RuntimeError('Stale process or incorrect Hermes aliases')
if runtime['approval_model']!=sys.argv[4] or runtime['unsafe_approvals'] is not False:
    raise RuntimeError('Fabric did not preserve native smart approvals')
folder=Path('/sandbox/artifacts/.fabric')/TRACE_RUNTIME
plugin=Path(runtime['relay_config'])
if not plugin.resolve().is_relative_to(folder.resolve()):
    raise RuntimeError('Wrong Relay runtime')
from nemo_relay import plugin as relay
result=relay.validate({},additional_plugins_toml=str(plugin))
if not any(d.get('selected') and d.get('plugin_id')=='nvidia.switchyard' and not d.get('failure')
           for d in result['dynamic_plugins']):
    raise RuntimeError('Switchyard failed native validation')
data=tomllib.loads(plugin.read_text())
if not any('switchyard' in item['manifest'] for item in data['plugins']['dynamic']):
    raise RuntimeError('Switchyard configuration missing')
if not (Path('/sandbox/traces/atof') / TRACE_RUNTIME).is_dir():
    raise RuntimeError('Missing Fabric ATOF directory')
Path('/sandbox/work').mkdir(exist_ok=True)
Path('/sandbox/config').mkdir(exist_ok=True)
Path('/sandbox/config/process.json').write_text(json.dumps({
    'pid':pid,'started_at':ready['timestamp'],'boot_id':ready['boot_id'],
    'runtime_id':TRACE_RUNTIME,'hermes_commit':sys.argv[2]}))
""",
        str(health["pid"]),
        cfg["hermes"]["source"]["ref"],
        json.dumps(cfg["evaluation"]["conditions"]),
        next(
            cfg["switchyard"]["targets"][route["target"]]["id"]
            for route in cfg["switchyard"]["routes"].values()
            if route["id"] == cfg["evaluation"]["conditions"]["baseline"]
        ),
    )
    require_idle()
    print("Hermes idle, baseline and routed available, Switchyard configured, accounting ready.")


def main() -> None:
    action, *args = sys.argv[1:]
    if action in {"ready", "smoke"}:
        from agent_stack.transport import forward

        with forward(RUNTIME, config()) as token:
            os.environ["HERMES_API_KEY"] = token
            managed_ready()
            if action == "smoke":
                smoke()
        return
    if action in {"prepare", "prepare-campaign"}:
        os.environ["HERMES_API_KEY"] = sandbox_exec(
            "print(open(HERMES_HOME+'/interfaces/api.token').read())"
        ).strip()
        prepare(campaign=action == "prepare-campaign")
    elif action == "snapshot":
        snapshot(Path(args[0]), int(args[1]), json.loads(args[2]) if len(args) > 2 else None)
    elif action in {"fixtures", "export-workspace"}:
        workspace(action, Path(args[0]))
    else:
        raise ValueError("Unknown helper operation")


if __name__ == "__main__":
    main()
