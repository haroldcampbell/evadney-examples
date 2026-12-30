import ctypes
import hashlib
import pwd
import http.client
import socket
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

mode, workspace = sys.argv[1:]
base = Path(workspace).resolve()
tool = base / "tool"
root = base / "root"
data = base / "data"
home = base / "home"
home.mkdir(exist_ok=True)
root.mkdir(exist_ok=True)
env = dict(HOME=str(home), USER="tester", LANG="C", PATH="/usr/bin:/bin", TMPDIR=str(base))
buf = ctypes.create_string_buffer(4096)
ctypes.CDLL("/usr/lib/libproc.dylib").proc_pidpath(os.getppid(), buf, len(buf))
ev = os.fsdecode(buf.value)
assert Path(ev).name == "ev"
statuses = ["Backlog", "Queued", "Working", "Needs you", "Ready to land", "Landed"]
moves = []
queries = []
board_state = dict(status="Queued", author="owner", editor=None, state="OPEN", body="Task", public=False)
responses = []
release_response = threading.Event()
paging = False
recheck = {}
children = []

def git(repo, *args):
    return subprocess.check_output(["/usr/bin/git", *args], cwd=repo, env=env, text=True).strip()

def card():
    return dict(id="card", project={"id": "p"}, isArchived=False, status=dict(name=board_state["status"]),
                content=dict(__typename="Issue", id="issue", number=12, title="Issue", body=board_state["body"],
                             author=dict(login=board_state["author"]), editor=board_state["editor"], lastEditedAt=board_state.get("lastEditedAt"),
                             repository=dict(nameWithOwner="owner/repository"), state=board_state["state"]))

extra_cards = []

class API(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        queries.append(request)
        q, v = request["query"], request["variables"]
        status = 200
        if self.headers["Authorization"] != "Bearer " + token:
            status, reply = 401, {}
        elif responses:
            status, reply = responses.pop(0)
            if status == 504:
                release_response.wait(12)
        elif q.startswith("mutation"):
            assert "updateProjectV2ItemFieldValue" in q and v["item"] in ["card","second"]
            if v["item"] == "card": board_state["status"] = v["option"]
            else: extra_cards[0]["status"]["name"] = v["option"]
            moves.append(v["option"])
            reply = dict(data=dict(updateProjectV2ItemFieldValue=dict(projectV2Item=dict(id=v["item"]))))
        elif "node(id:" in q:
            board_state.update(recheck)
            reply = dict(data=dict(node=next((c for c in extra_cards if c["id"] == v["id"]), card())))
        else:
            project = dict(id="p", public=board_state["public"], closed=False,
                           field=dict(id="s", options=[dict(id=s, name=s) for s in statuses]),
                           items=dict(pageInfo=dict(hasNextPage=False, endCursor=None), nodes=extra_cards+[card()]))
            if paging and v["after"] is None:
                project["items"]["pageInfo"] = dict(hasNextPage=True,endCursor="2")
            elif paging and v["after"] == "2":
                if paging == "fail":
                    status = 503
                else:
                    project["items"]["nodes"] = []
            reply = dict(data=dict(user=dict(projectV2=project)))
        body = json.dumps(reply).encode()
        self.send_response(status)
        if status == 429:
            self.send_header("Retry-After","1")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError,ConnectionResetError):
            pass

port = int((base/"port").read_text()) if mode == "2204-end" else 0
server = ThreadingHTTPServer(("127.0.0.1", port), API)
thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": .02}, daemon=True)
thread.start()
proj = root / "evadney-proj"
session = root / "worktrees/i12"
task = data / "tasks/i12"
token = hashlib.sha256(str(base).encode()).hexdigest()

def setup():
    for name in ["evadney-proj", "evadney-lang", "evadney-examples"]:
        repo = root / name
        repo.mkdir()
        git(repo, "init", "-q", "-b", "main")
        git(repo, "config", "user.email", "test@example.invalid")
        git(repo, "config", "user.name", "Test")
        (repo / ".gitignore").write_text("release/current\n")
        git(repo, "add", ".gitignore")
        git(repo, "commit", "-qm", "initial")
    release = root / "evadney-lang/release"
    (release / "versions/candidate").mkdir(parents=True)
    (release / "current").symlink_to("versions/candidate")
    (root / "evadney-lang/release/README").touch()
    git(root / "evadney-lang", "add", "release/README")
    git(root / "evadney-lang", "commit", "-qm", "release")
    agents = proj / ".agents"
    (agents / "guides").mkdir(parents=True)
    (agents / "tasks").mkdir()
    (agents / "tasks/.keep").touch()
    (agents / "guides/issue-kickoff.md").write_text("Task {{NAME}} {{ISSUE}} {{TITLE}} {{BODY}} {{RELEASE}}")
    shutil.copy(tool / "tests/fixtures/up/wt.sh", agents)
    for name in ["codex", "gh"]:
        shutil.copy(tool / "tests/fixtures/up" / name, base / name)
        (base / name).chmod(0o700)
    (base / "version").write_text("0.180.0")
    config = dict(schema=1, board=dict(owner="owner", number=7), repository="owner/repository",
                  authors=["owner"], gh=str(base / "gh"), path="/usr/bin:/bin",
                  codex=dict(executable=str(base / "codex"), checkedVersion="0.180.0", model="m", effort="medium"),
                  api=f"http://127.0.0.1:{server.server_port}/graphql")
    (agents / "orchestrator.json").write_text(json.dumps(config))
    git(proj, "add", ".agents")
    git(proj, "commit", "-qm", "settings")
    scenario(dict(progress="handed off", message="Finish task"))

def scenario(*steps):
    (base / "scenario").write_text(json.dumps(steps))

def cmd(verb="up", *args):
    return [ev,"run","--manifest",str(tool / "ev.json"),str(base / "tool.evb"),"--",verb,"--root",str(root),"--data",str(data),*args]

def once(step=None, expected=0):
    result = subprocess.run(cmd("up","--once"), env=dict(env, **({"EV_ORCHESTRATOR_STOP_AFTER":step} if step else {})), capture_output=True, text=True, timeout=15)
    assert result.returncode == expected, (result.returncode,result.stdout,result.stderr)
    return result.stdout + result.stderr

def until(test, seconds=10):
    deadline = time.monotonic()+seconds
    while not test():
        assert time.monotonic() < deadline, (moves, queries[-1:], list(task.glob("*")))
        time.sleep(.015)

def advance(status):
    def done():
        once()
        return board_state["status"] == status
    until(done)

def result(n):
    return json.loads((task / f"{n:03}.result.json").read_text())

def interruptions():
    for step in ["worktree","prompt","launch","card","stage","commit","message","result"]:
        poll = cmd("up","--poll-ms","10")
        interrupted = subprocess.run(poll,env=dict(env,EV_ORCHESTRATOR_STOP_AFTER=step),
                                     capture_output=True,timeout=10)
        assert interrupted.returncode == 79, (step,interrupted.stderr)
        supervisor = subprocess.Popen(poll,env=env,stdout=subprocess.DEVNULL)
        try:
            until(lambda: board_state["status"] == "Ready to land")
        finally:
            supervisor.terminate()
            supervisor.wait(3)
        assert (base/"counter").read_text() == "1", step
        assert git(proj,"rev-list","--count","main..agent/i12") == "1", step
        assert result(1)["commits"]["evadney-proj"] == git(proj,"rev-parse","agent/i12"), step
        for name in ["evadney-proj","evadney-lang","evadney-examples"]:
            git(root/name,"worktree","remove","--force",str(session/name))
            git(root/name,"branch","-D","agent/i12")
        shutil.rmtree(session)
        shutil.rmtree(data)
        (base/"counter").unlink()
        (base/"agent-0.json").unlink()
        board_state["status"] = "Queued"

def case_2201():
    for field, value in [("status","Backlog"),("author","other"),("editor",{"login":"other"}),("lastEditedAt","2026-12-29T10:00:00Z"),("state","CLOSED")]:
        old = board_state.get(field)
        board_state[field] = value
        refused = field in ["author","editor","lastEditedAt"]
        assert ("ignored" in once(expected=int(refused))) == refused, field
        assert not session.exists()
        board_state[field] = old
    recheck.update(editor={"login":"other"})
    assert "ignored" in once(expected=1)
    assert not session.exists()
    recheck.clear()
    board_state["editor"] = None
    once()
    assert moves == ["Working"] and "editor{login}" in queries[-2]["query"]


def case_2202():
    scenario(dict(progress="implementing",message="Start work",claimed_status="handed off"),dict(progress="handed off",message="Finish"))
    advance("Ready to land")
    assert result(2)["state"] == "Exited" and result(1)["digest"] != result(2)["digest"]
    for directory in [data, data/"tasks", task,task/"001"]:
        assert directory.stat().st_mode & 0o777 == 0o700, directory
    for f in [data/"up.lock",task/"001.prompt",task/"001.result.json",task/"001/stdout"]:
        assert f.stat().st_mode & 0o777 == 0o600, f
    args = json.loads((base / "agent-1.json").read_text())[0]
    assert args[1:3] == ["exec","resume"] and args[-2] == "thread-test" and "-C" not in args


def case_2204_start():
    scenario(dict(delay=301, code=7))
    (base/"port").write_text(str(server.server_port))
    once()
    until((base/"counter").exists)


def case_2204_end():
    board_state["status"] = "Working"
    def recorded():
        once()
        return (task/"001.result.json").exists()
    until(recorded, 15)
    assert result(1)["exitCode"] == 7


def case_2205():
    interruptions()


def case_2206():
    scenario(dict(delay=600))
    proc = subprocess.Popen(cmd("up","--poll-ms","50"),env=env,stdout=subprocess.DEVNULL)
    children.append(proc)
    until((base/"counter").exists)
    assert "up.lock" in once(expected=1)
    proc.terminate()
    proc.wait(3)
    once()
    assert not (task/"001.result.json").exists() and (base/"counter").read_text() == "1"


def case_2207():
    scenario(dict(delay=600,child=True))
    once()
    until((base/"child").exists)
    board_state["status"] = "Backlog"
    start = time.monotonic()
    once()
    assert time.monotonic()-start < 10 and session.is_dir()
    once()
    assert result(1)["state"] == "Stopped"
    pid = int((base/"child").read_text())
    def gone():
        try:
            os.kill(pid,0)
        except ProcessLookupError:
            return True
        return False
    until(gone, 2)


def case_2208():
    global paging
    responses.append((503,{}))
    once(expected=1)
    responses.append((200,{"data":{}}))
    once(expected=1)
    assert not session.exists()
    paging = "fail"
    once(expected=1)
    assert not session.exists() and queries[-1]["variables"]["after"] == "2"
    responses.append((429,{}))
    start = time.monotonic()
    once(expected=1)
    assert time.monotonic()-start >= 1
    paging = True
    responses.extend([(401,{}),(503,{})])
    scenario(dict(delay=600))
    poller = subprocess.Popen(cmd("up","--poll-ms","10"),env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    children.append(poller)
    until(lambda: moves == ["Working"])
    poller.terminate()
    poller.wait(3)
    responses.append((504,{}))
    once(expected=1)
    release_response.set()
    assert not (task/"001.result.json").exists()
    responses.append((200,{"errors":[{}],"data":{}}))
    once(expected=1)
    assert not (task/"001.result.json").exists()
    board_state["status"] = "Backlog"
    once()
    once()
    assert result(1)["state"] == "Stopped"


def case_2209():
    scenario(dict(progress="handed off",message="Finish",nested=True,rewrite_gitfile=True),
             dict(link_repository=True))
    advance("Needs you")
    assert "nested repository" in result(1)["refused"]
    assert "nested repository" in (task/"002.prompt").read_text()
    assert result(1)["commits"]["evadney-lang"] == git(root/"evadney-lang","rev-parse","agent/i12")
    assert git(root/"evadney-lang","rev-list","--count","main..agent/i12") == "1"
    assert (session/"evadney-proj").is_symlink()
    assert "real repository folder" in result(2)["failure"]
    assert git(proj,"rev-list","--count","main..agent/i12") == "0"
    assert git(proj,"rev-list","--count","main") == "2"


def hostile():
    scenario(dict(progress="handed off",message="Finish",hostile=True))
    until(lambda: (once(), (task/"002.result.json").exists())[1])
    assert "nested repository" in result(1)["refused"] and "nested repository" in result(2)["refused"]
    ran = base/"hostile-ran"
    assert not ran.exists(), ran.read_text()
    # Control: the same repository does run its program for careless Git.
    board_state["status"] = "Backlog"
    once()
    git(session/"evadney-proj","add","-A")
    time.sleep(1.1)
    (session/"evadney-proj/nested/file").write_text("cccc\n")
    git(session/"evadney-proj","add","-A")
    assert "clean" in ran.read_text()


def case_2210():
    scenario(dict(progress="handed off",message="Made by Codex"),dict(progress="handed off",message="Finish"))
    advance("Ready to land")
    assert "AI tool" in (task/"002.prompt").read_text() and not result(1)["commits"]


def case_2211():
    scenario(dict(delay=600))
    # Observe the actual child at the exec boundary. Use that same argv and
    # environment for execve so no credentials enter a diagnostic or log.
    entry = """import hashlib, json, os, sys
from pathlib import Path
workspace = Path(sys.argv[1])
argv = sys.argv[2:]
environment = dict(os.environ)
marker = hashlib.sha256(str(workspace).encode()).hexdigest()
if marker in json.dumps([argv, environment]):
    sys.exit("credential in poller launch")
(workspace/"checked-poller").touch()
os.execve(argv[0], argv, environment)
"""
    poller = subprocess.Popen(["/usr/bin/python3","-c",entry,str(base),*cmd("up","--poll-ms","200")],
                              env=dict(env,TEST_PARENT_ONLY="1"),stdout=subprocess.DEVNULL)
    children.append(poller)
    until((base/"agent-0.json").exists)
    args,agent_env = json.loads((base/"agent-0.json").read_text())
    expected = dict(env, TMPDIR=str(session/"scratch"))
    # Apple's python3 launcher adds SDK and locale entries before the script.
    baseline = json.loads(subprocess.check_output(["/usr/bin/python3","-c",
        "import json,os;print(json.dumps(dict(os.environ)))"],env=expected))
    assert agent_env == baseline, sorted(set(agent_env) ^ set(baseline))
    for p in base.rglob("*"):
        if p.is_file() and not p.is_symlink():
            assert token.encode() not in p.read_bytes(), p
    assert all(token not in json.dumps(value) for value in [args,agent_env,queries,poller.args,env])
    assert (base/"checked-poller").exists() and poller.poll() is None


def case_2212():
    conf = proj/".agents/orchestrator.json"
    original = conf.read_text()
    conf.write_text("{}")
    # An unstaged change must not override the committed config.
    board_state["status"] = "Backlog"
    once()
    git(proj,"add",".agents/orchestrator.json")
    git(proj,"commit","-qm","Incomplete settings")
    assert "schema" in once(expected=1)
    conf.write_text(original)
    git(proj,"add",".agents/orchestrator.json")
    git(proj,"commit","-qm","Restore settings")
    (base/"version").write_text("0")
    assert "checkedVersion" in once(expected=1)
    (base/"version").write_text("0.180.0")
    board_state["public"] = True
    assert "private board" in once(expected=1)
    board_state["public"] = False
    statuses.remove("Backlog")
    assert "Backlog" in once(expected=1)
    assert not session.exists()


def case_2213():
    executable = shutil.which("codex",path="/opt/homebrew/bin:/usr/local/bin:/usr/bin")
    if not executable:
        return "SKIP 2213: codex is missing"
    conf = proj/".agents/orchestrator.json"
    config = json.loads(conf.read_text())
    config["codex"]["executable"] = executable
    config["path"] = "/opt/homebrew/opt/node@22/bin:/opt/homebrew/bin:/usr/bin:/bin"
    conf.write_text(json.dumps(config))
    git(proj,"add",".agents/orchestrator.json")
    git(proj,"commit","-qm","Select installed Codex")
    # The keychain and the GitHub sign-in belong to the real home folder.
    user = pwd.getpwuid(os.getuid())
    real = dict(env,HOME=user.pw_dir,USER=user.pw_name)
    gh = shutil.which("gh",path="/opt/homebrew/bin:/usr/local/bin")
    if not gh or subprocess.run([gh,"auth","token"],env=real,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode:
        return "SKIP 2213: gh is not signed in"
    config["gh"] = gh
    conf.write_text(json.dumps(config))
    git(proj,"commit","-qam","Select installed gh")
    check = subprocess.run([ev,"run","--manifest",str(tool/"ev.json"),str(base/"tool.evb"),
                            "check-sandbox","--root",str(root)],env=real,capture_output=True,text=True)
    if "host denied sandbox startup" in check.stderr:
        return "SKIP 2213: host denied nested sandbox startup"
    assert check.returncode == 0 and check.stdout.count(": blocked\n") == 15, (check.stdout,check.stderr)


def case_2214():
    shutil.rmtree(proj/".agents/tasks")
    folder = root/"worktrees/w/evadney-proj/.agents/tasks"
    folder.mkdir(parents=True)
    (folder/"w-progress.md").write_text("Status: blocked")
    (task/"001").mkdir(parents=True)
    read_args = ["--data",str(data)]
    out = subprocess.check_output([ev,"run",str(base/"tool.evb"),"status","--json",*read_args],env=env,cwd=proj,text=True)
    report = json.loads(out)
    assert [i["agent"] for i in report["working"]] == ["i12"]
    assert [i["agent"] for i in report["needsYou"]] == ["w"]
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        port = sock.getsockname()[1]
    server_process = subprocess.Popen([ev,"run",str(base/"tool.evb"),"serve","--port",str(port),*read_args],
                                     env=dict(env,EV_CAPABILITIES="network"),cwd=proj,stdout=subprocess.DEVNULL)
    children.append(server_process)
    def matches():
        conn = http.client.HTTPConnection("127.0.0.1",port,timeout=2)
        try:
            conn.request("GET","/api/status")
            return json.load(conn.getresponse()) == report
        except ConnectionRefusedError:
            return False
        finally:
            conn.close()
    until(matches)


def case_2215():
    advance("Ready to land")
    assert all(q["query"].startswith("query") or q["query"].count("mutation") == 1 and "updateProjectV2ItemFieldValue" in q["query"] for q in queries)
    assert git(proj,"rev-list","--count","main") == "2"


def case_2216():
    scenario(dict(code=1,error="line\n\033[31m"))
    once()
    output = []
    def finished():
        output.append(once())
        return board_state["status"] == "Needs you"
    until(finished)
    assert "\033" not in "".join(output) and "\\x1b" in "".join(output)


def recovery():
    scenario(dict(thread=False,code=1),dict(id="fresh",progress="implementing",message="start"),
             dict(id="different",progress="implementing again",message="next"),
             dict(id="different",progress="handed off",message="finish"))
    advance("Needs you")
    board_state["status"] = "Queued"
    once()
    assert (task/"002.prompt").read_text() == (task/"001.prompt").read_text()
    advance("Needs you")
    assert "different thread id" in result(3)["failure"]
    board_state["status"]="Queued"
    advance("Ready to land")
    argv,_ = json.loads((base/"agent-3.json").read_text())
    assert argv[-2] == result(4)["thread"] == "different"

def slot():
    scenario(dict(progress="implementing",message="start"),dict(progress="handed off",message="finish"))
    once()
    second = card()
    second.update(id="second",status=dict(name="Queued"))
    second["content"].update(id="second-issue",number=13)
    extra_cards.append(second)
    until(lambda: (once(), (task/"002").exists())[1])
    assert not (root/"worktrees/i13").exists()

def isolation():
    scenario(dict(delay=600))
    once()
    bad = data/"tasks/i13/001"
    bad.mkdir(parents=True)
    (bad.parent/"001.result.json").write_text("invalid")
    board_state["status"]="Backlog"
    message=once(expected=1)
    assert "stopped" in message and "i13" in message
    board_state["status"]="Queued"
    once(expected=1)
    assert not (task/"002").exists()

def version_change():
    (base/"version").write_text("different")
    message=once(expected=1)
    assert "different" in message and "0.180.0" in message and "check-sandbox" in message

    (base/"version").write_text("0.180.0")
    board_state["status"]="Backlog"
    scenario(dict(delay=600))
    log=base/"poller.log"
    with log.open("w") as output:
        poller=subprocess.Popen(cmd("up","--poll-ms","15"),env=env,stdout=output,stderr=output)
    children.append(poller)
    until(lambda: len(queries)>=2)
    assert (base/"version-checks").read_text().count("check") == 2  # failed startup plus live poller startup
    (base/"version").write_text("different")
    board_state["status"]="Queued"
    until(lambda: "different" in log.read_text())
    count=len(queries)
    until(lambda: len(queries)>=count+2)
    assert log.read_text().count("different")==1 and not task.exists()
    board_state["public"]=True
    until(lambda: "private board" in log.read_text())
    (base/"version").write_text("0.180.0")
    assert not task.exists()
    board_state["public"]=False
    until(lambda: (base/"counter").exists())
    conf=proj/".agents/orchestrator.json"
    conf.write_text("{}")
    git(proj,"commit","-qam","Invalid settings while running")
    until(lambda: "schema" in log.read_text())
    board_state["status"]="Backlog"
    until(lambda: (task/"001.result.json").exists())
    assert result(1)["state"]=="Stopped" and poller.poll() is None

def wording():
    scenario(dict(progress="implementing",message="page cursor and codexes"),dict(progress="implementing step two",message="Generated with tools"),
             dict(progress="implementing step three",message="Changes\nCO-AUTHORED-BY: example"),dict(progress="handed off",message="Use GpT-6"))
    once()
    until(lambda: (once(), (task/"001.result.json").exists())[1])
    assert result(1)["refused"] == ""
    until(lambda: (once(), (task/"002.result.json").exists())[1])
    assert "'Generated with'" in result(2)["refused"]
    until(lambda: (once(), (task/"003.result.json").exists())[1])
    assert "'CO-AUTHORED-BY:'" in result(3)["refused"]
    until(lambda: (once(), (task/"004.result.json").exists())[1])
    assert "'GpT'" in result(4)["refused"]

def stopped_status():
    task.mkdir(parents=True)
    (task/"001").mkdir()
    (task/"001.result.json").write_text(json.dumps(dict(state="Stopped",failure="Stopped",next="Needs you",reason="Stopped")))
    report=json.loads(subprocess.check_output(cmd("status","--json"),env=env))
    assert not any(report[k] for k in ["working","needsYou"])
    progress=session/"evadney-proj/.agents/tasks/i12-progress.md"
    progress.parent.mkdir(parents=True)
    progress.write_text("Status: blocked\n## Waiting on the maintainer\n- Continue?\n")
    report=json.loads(subprocess.check_output(cmd("status","--json"),env=env))
    assert [item["agent"] for item in report["needsYou"]] == ["i12"]

def quiet():
    board_state["status"]="Backlog"
    assert once() == once() == "" and moves == []

cases = {
    "recovery": recovery,
    "slot": slot,
    "isolation": isolation,
    "version_change": version_change,
    "wording": wording,
    "stopped_status": stopped_status,
    "quiet": quiet,
    "hostile": hostile,

    "2201": case_2201,
    "2202": case_2202,
    "2204-start": case_2204_start,
    "2204-end": case_2204_end,
    "2205": case_2205,
    "2206": case_2206,
    "2207": case_2207,
    "2208": case_2208,
    "2209": case_2209,
    "2210": case_2210,
    "2211": case_2211,
    "2212": case_2212,
    "2213": case_2213,
    "2214": case_2214,
    "2215": case_2215,
    "2216": case_2216,
}

try:
    if mode != "2204-end":
        setup()
    outcome = cases[mode]()
    print(outcome or "ok")
finally:
    release_response.set()
    for p in children:
        if p.poll() is None:
            p.terminate()
            p.wait(5)
    server.shutdown()
    thread.join()
    server.server_close()
