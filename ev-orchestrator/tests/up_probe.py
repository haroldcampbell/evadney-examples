import ctypes
import hmac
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
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

mode, workspace = sys.argv[1:]
base = Path(workspace).resolve()
tool = base / "tool"
root = base / ("root with ' quote" if mode in ("2407", "2412") else "root")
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
keychain = b""
key_lock=threading.Lock()
comments = []
field_writes = []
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
    return dict(id="card", project={"id": "p"}, isArchived=False, afterIssues=dict(text=board_state.get("after","")), harness=dict(name=board_state.get("harness","")), status=dict(name=board_state["status"]),
                content=dict(__typename="Issue", id="issue", number=12, title="Issue", body=board_state["body"],
                             author=dict(login=board_state["author"]), editor=board_state["editor"], lastEditedAt=board_state.get("lastEditedAt"),
                             repository=dict(nameWithOwner="owner/repository"), state=board_state["state"]))

extra_cards = []

class API(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        assert self.path == "/keychain"
        with key_lock:
            self.send_response(200 if keychain else 404)
            self.end_headers()
            self.wfile.write(keychain)

    def do_POST(self):
        global keychain
        if self.path == "/keychain":
            value=self.rfile.read(int(self.headers["Content-Length"]))
            with key_lock:
                self.send_response(409 if keychain else 201)
                if not keychain: keychain=value
            self.end_headers()
            return
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        time.sleep(board_state.get("delay",0))
        queries.append(request)
        q, v = request["query"], request["variables"]
        status = 200
        if self.headers["Authorization"] != "Bearer " + token:
            status, reply = 401, {}
        elif responses:
            status, reply = responses.pop(0)
            if status == 504:
                release_response.wait(12)
        elif "addComment(" in q:
            comments.append(v["body"])
            reply = dict(data=dict(addComment=dict(commentEdge=dict(node=dict(id="comment")))))
        elif "comments(last:" in q:
            reply = dict(data=dict(node=dict(comments=dict(nodes=[dict(body=b,viewerDidAuthor=True) for b in comments]))))
        elif q.startswith("mutation"):
            assert "updateProjectV2ItemFieldValue" in q and v["item"] in {"card", *(c["id"] for c in extra_cards)}
            if v["field"] in ("h", "agent-status"):
                field_writes.append((v["item"], v["field"], v["option"]))
            elif v["item"] == "card": board_state["status"] = v["option"]
            else: next(c for c in extra_cards if c["id"]==v["item"])["status"]["name"] = v["option"]
            if v["field"] == "s": moves.append(v["option"])
            reply = dict(data=dict(updateProjectV2ItemFieldValue=dict(projectV2Item=dict(id=v["item"]))))
        elif "node(id:" in q:
            board_state.update(recheck)
            reply = dict(data=dict(node=next((c for c in extra_cards if c["id"] == v["id"]), card())))
        else:
            project = dict(id="p", public=board_state["public"], closed=False,
                           field=dict(id="s", options=[dict(id=s, name=s) for s in statuses]),
                           items=dict(pageInfo=dict(hasNextPage=False, endCursor=None), nodes=extra_cards+[card()]))
            if board_state.get("fields", True):
                project.update(harnessField=dict(id="h", options=[dict(id=h,name=h) for h in ("Codex","Claude")]),
                               agentStatus=dict(id="agent-status",dataType="TEXT"))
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
            self.send_header("Retry-After", str(board_state.get("retry",1)))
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
    (base/"keychain-port").write_text(str(server.server_port))
    for name in ["codex", "gh","security"]:
        shutil.copy(tool / "tests/fixtures/up" / name, base / name)
        (base / name).chmod(0o700)
    (base / "version").write_text("0.180.0")
    config = dict(limits=dict(availableBytes=8589934592),security=str(base/"security"),keychainService="fixture",schema=1, board=dict(owner="owner", number=7), repository="owner/repository",
                  authors=["owner"], gh=str(base / "gh"), path="/usr/bin:/bin",
                  codex=dict(executable=str(base / "codex"), checkedVersion="0.180.0", model="m", effort="medium"),
                  api=f"http://127.0.0.1:{server.server_port}/graphql")
    (agents/"guides/rebase-note.md").write_text("Rebase to {{HEADS}}. Release {{RELEASE}}.")
    (agents/"guides/review-kickoff.md").write_text("Fixture {{KIND}} review against {{BASE}}.")
    if mode in {"2202","2205","2210","2215","recovery","2301","2306","2308","2405_free","2409","2414","2414_no_commit"}:
        shutil.copy(base/"codex", base/"claude")
        config.update(claude=dict(executable=str(base/"claude"), checkedVersion="2.1.345", model="sonnet", effort="high"))
    (agents / "orchestrator.json").write_text(json.dumps(config))
    git(proj, "add", ".agents")
    git(proj, "commit", "-qm", "settings")
    scenario(dict(progress="handed off", message="Finish task"))

def configure(**changes):
    file = proj/".agents/orchestrator.json"
    config = json.loads(file.read_text())
    if "limits" in changes: changes["limits"] = {"availableBytes":8589934592, **changes["limits"]}
    config.update(changes)
    file.write_text(json.dumps(config))
    git(proj, "commit", "-qam", "Configure case")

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
    until(done, seconds=30)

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
    assert moves == ["Working"] and any("editor{login}" in request["query"] for request in queries)


def case_2202():
    scenario(dict(progress="implementing",message="Start work",claimed_status="handed off"),dict(progress="handed off",message="Finish"))
    advance("Ready to land")
    assert result(2)["state"] == "Exited" and result(1)["digest"] != result(2)["digest"]
    for directory in [data, data/"tasks", task,task/"001"]:
        assert directory.stat().st_mode & 0o777 == 0o700, directory
    for f in [data/"up.lock",task/"001.prompt",task/"001.result.json",task/"001/stdout"]:
        assert f.stat().st_mode & 0o777 == 0o600, f
    args = json.loads((base / "agent-1.json").read_text())[0]
    assert args[1:3] == ["exec","resume"] and args[-3:-1] == ["thread-test","--"] and "-C" not in args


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
    assert "github.retry" in [file.name for file in data.iterdir()]
    requests = len(queries)
    once(expected=1)
    assert len(queries) == requests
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
    available = subprocess.run([executable, "sandbox", "--", "/usr/bin/true"], cwd=base, env=dict(env,PATH="/opt/homebrew/opt/node@22/bin:/usr/bin:/bin"), capture_output=True)
    if b"sandbox_apply" in available.stderr:
        return "SKIP 2213: host denied nested sandbox startup"
    assert available.returncode==0, "Codex sandbox preflight failed"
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
    assert [i["agent"] for i in report["agentsRunByHand"]] == ["w"]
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
    assert all(q["query"].startswith("query") or q["query"].count("mutation") == 1 and any(m in q["query"] for m in ("updateProjectV2ItemFieldValue","addComment")) for q in queries)
    assert git(proj,"rev-list","--count","main") == "2"


def case_2216():
    configure(limits=dict(retryMS=1))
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
    configure(limits=dict(retryMS=1))
    until(lambda: (once(), (task/"002").exists())[1])
    assert (task/"002.prompt").read_text() == (task/"001.prompt").read_text()
    advance("Needs you")
    assert "different thread id" in result(3)["failure"]
    board_state["status"]="Queued"
    advance("Ready to land")
    argv,_ = json.loads((base/"agent-3.json").read_text())
    assert argv[-3] == result(4)["thread"] == "different"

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
    folder = home/".vscode/extensions/evadney-language.ev-orchestrator-0.1.0"
    folder.parent.mkdir(parents=True)
    folder.touch()
    hint = once()
    assert "README, VS Code" in hint and "ev run" not in hint
    folder.unlink()
    folder.mkdir()
    assert once() == once() == "" and moves == []


def decision(kind, *args, expected=0, step=None):
    proc = subprocess.run(cmd(kind,"i12",*args), env=dict(env, **({"EV_ORCHESTRATOR_STOP_AFTER":step} if step else {})),
                          capture_output=True,text=True,timeout=10)
    assert proc.returncode == expected, (kind,proc.returncode,proc.stderr)
    return proc.stdout.strip() if not proc.returncode else proc.stderr.strip()

spec_name = "specs/example/milestone.md"
spec_body = "# Plan\n**Status:** proposed\n- [ ] first\n```md\n## Status\nkeep\n```\n## Status\nomit\n# More\nkeep again\n"
def spec_step(status="awaiting approval", files=None):
    return dict(progress=status,milestone=spec_name,message="Record spec",files=files if files is not None else {spec_name:spec_body})

def approval_wait(*later):
    scenario(spec_step(),*later)
    advance("Needs you")
    preview=decision("approve")
    assert "milestone.md" in preview
    return preview.splitlines()[-1]

def case_2301():
    scenario(dict(progress="blocked",message="Ask"),dict(progress="handed off",message="Finish"))
    advance("Needs you")
    words='--say “yes”\nwith "quotes"\n'
    decision("answer",words)
    advance("Ready to land")
    argv=json.loads((base/"agent-1.json").read_text())[0]
    assert argv[-3:]==["thread-test","--",words] and (task/"002.prompt").read_text()==words

def case_2302():
    code=approval_wait(dict(delay=30))
    decision("approve",code,expected=79,step="spec-copy")
    assert not (task/"001.answer.json").exists()
    decision("approve",code,expected=79,step="answer-file")
    once("launch",79)
    until(lambda: (base/"agent-1.json").exists())
    decision("stop",expected=79,step="stop-file")
    responses.append((503,{}))
    once(expected=1)
    assert not (task/"002.result.json").exists()
    recorded(2)
    once("comment",79)
    advance("Needs you")
    assert len(set(comments))==len(comments) and (base/"counter").read_text()=="2" and result(2)["reason"]=="You stopped it"

def case_2303():
    scenario(dict(progress="blocked",message="Ask",delay=.6))
    once()
    decision("answer","premature",expected=1)
    advance("Needs you")
    for words in ["","-","approve","Approved by the maintainer, yes","x"*16385]:
        decision("answer",words,expected=1)
    contenders=[subprocess.Popen(cmd("answer","i12",str(i)),env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL) for i in range(2)]
    assert sorted(p.wait(5) for p in contenders)==[0,1]
    decision("answer","late",expected=1)

def case_2304():
    code=approval_wait(spec_step("handed off",{}))
    decision("approve","00000000",expected=1)
    file=session/"evadney-proj"/spec_name
    file.write_text(spec_body+"edit")
    decision("approve",code,expected=1)
    git(session/"evadney-proj","commit","-qam","Update spec")
    decision("approve",code,expected=1)
    assert not (task/"001.answer.json").exists()
    code=decision("approve").splitlines()[-1]
    registered=session/"evadney-proj/.git"
    saved=registered.read_bytes()
    registered.write_text("gitdir: /missing-fixture-registration")
    decision("approve",code,"A note")
    registered.write_bytes(saved)
    claude_config()
    advance("Ready to land")
    assert code in (task/"002.prompt").read_text() and (task/"002.prompt").read_text().endswith("\nA note")

def case_2305():
    ignored=spec_body.replace("[ ]","[x]").replace("proposed","done").replace("omit","done")
    old="specs/example/old.md"
    deleted="specs/example/remove.md"
    new="specs/example/sub/moved.md"
    later=spec_step("handed off",{spec_name:ignored.replace("\nkeep\n","\nchanged\n"),old:None,deleted:None,new:"Move","specs/example/added.md":"Added"})
    scenario(spec_step(files={spec_name:spec_body,old:"Move",deleted:"Remove"}),
             spec_step("blocked",{spec_name:ignored,"specs/example/closeout.md":"Done"}),later)
    advance("Needs you")
    code=decision("approve").splitlines()[-1]
    decision("approve",code)
    until(lambda:(once(),(task/"002.result.json").exists())[1])
    assert result(2)["spec"]["digest"]==result(1)["spec"]["digest"]
    decision("answer","Continue")
    until(lambda:(once(),(task/"003.result.json").exists())[1])
    assert all(name in result(3)["reason"] for name in ["old.md","remove.md","sub/moved.md","added.md","milestone.md"])
    assert result(3)["next"]=="Needs you"
    report=json.loads(subprocess.check_output(cmd("status","--json"),env=env))
    assert set(report["needsYou"][0]["changed"])=={"old.md","remove.md","sub/moved.md","added.md","milestone.md"}
    assert (task/"001.spec/old.md").read_text()=="Move"

def case_2308():
    scenario(dict(delay=60,child=True),dict(progress="handed off",message="Finish"))
    once()
    until(lambda:(base/"child").exists())
    started=time.monotonic()
    decision("stop")
    def gone():
        try: os.kill(int((base/"child").read_text()),0)
        except ProcessLookupError: return True
        return False
    until(gone,seconds=10)
    assert time.monotonic()-started<10
    advance("Needs you")
    assert result(1)["failure"]=="" and result(1)["reason"]=="You stopped it" and session.exists()
    decision("answer","Finish")
    advance("Ready to land")

def lock_holder():
    # An agent can lock files that it can only read.
    scenario(dict(delay=60))
    once()
    until(lambda:(base/"agent-pid").exists())
    (task/"001.decision.lock").touch()
    holder=subprocess.Popen([sys.executable,"-c","import fcntl,sys,time\nf=[open(p) for p in sys.argv[1:]]\nfor x in f: fcntl.flock(x,fcntl.LOCK_EX)\nprint(1,flush=True); time.sleep(60)",str(task/"001.decision.lock"),str(data/"up.probe.lock")],stdout=subprocess.PIPE)
    children.append(holder)
    holder.stdout.readline()
    started=time.monotonic()
    decision("stop")
    assert (task/"001.stop.json").exists() and time.monotonic()-started<10
    blocked=subprocess.run(cmd("up","--once"),env=env,capture_output=True,text=True,timeout=10)
    assert blocked.returncode==1 and "up.lock" in blocked.stderr

def case_2309():
    code=approval_wait(dict(delay=60))
    decision("approve",code,"PRIVATE NOTE")
    once("comment",79)
    until(lambda:(base/"agent-1.json").exists())
    decision("stop")
    advance("Needs you")
    once()
    states = [c for c in comments if "<!-- ev-orchestrator i12 state " in c]
    decisions = [c for c in comments if c not in states]
    assert [c.splitlines()[0] for c in states] == moves
    assert len(decisions) == 2 and code in decisions[0] and result(1)["spec"]["commit"] in decisions[0]
    spec = result(2)["spec"]
    assert decisions[1].splitlines()[0] == f"Stopped run 2 at {spec['commit']} ({spec['digest'][:8]})"
    assert (task/"001.answer.comment").exists() and (task/"002.stop.comment").exists()
    assert all("PRIVATE NOTE" not in c and spec_body not in c for c in comments)

def case_2313():
    scenario(dict(progress="implementing",message="Work"))
    advance("Needs you")
    assert "three runs" in result(3)["reason"]
    decision("answer","Continue from limit")
    until(lambda:(once(),(task/"004.result.json").exists())[1])
    assert result(4)["next"]=="continue"
    # Seed an older run history at the hard limit, then resume it twice.
    for n in range(5,21):
        (task/f"{n:03}").mkdir()
        record=dict(result(4),next="Needs you",reason="20 runs")
        (task/f"{n:03}.result.json").write_text(json.dumps(record))
    decision("answer","Another run")
    until(lambda:(once(),(task/"021.result.json").exists())[1])
    assert result(21)["next"]=="continue"


def start_panel():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        port=sock.getsockname()[1]
    proc=subprocess.Popen(cmd("serve","--port",str(port)),env=env,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
    children.append(proc)
    def ready():
        if proc.poll() is not None: raise AssertionError("serve exited")
        try: return wire(port,"GET","/")[0]==200
        except OSError: return False
    until(ready)
    return port

def wire(port,method,route,body=None,headers=None):
    conn=http.client.HTTPConnection("127.0.0.1",port,timeout=5)
    try:
        conn.request(method,route,body,headers or {})
        response=conn.getresponse()
        return response.status,response.read()
    finally: conn.close()

def signed(port,body):
    return hmac.new(bytes.fromhex(keychain.decode()),b"decision"+str(port).encode()+b"\n"+body,"sha256").hexdigest()

def case_2306():
    advance("Ready to land")
    port=start_panel()
    body=json.dumps(dict(kind="answer",agent="i12",run=2,text='-one\n"two"')).encode()
    for sig in [None,"0"*64,signed(port+1,body),signed(port,body+b" ")]:
        headers={"X-Ev-Signature":sig} if sig else {}
        assert wire(port,"POST","/api/decide",body,headers)[0]==403
        assert not (task/"002.answer.json").exists()
    assert wire(port,"POST","/api/decide",body,{"X-Ev-Signature":signed(port,body)})[0]==200
    once()
    assert (task/"003.prompt").read_text()=='-one\n"two"'

def case_2307():
    exe=shutil.which("codex",path="/opt/homebrew/bin:/usr/local/bin")
    if not exe: return "SKIP 2307: Codex unavailable"
    code=approval_wait()
    def sandbox(args):
        return subprocess.run([exe,"sandbox","-c",'sandbox_mode="workspace-write"',"-c","sandbox_workspace_write.network_access=true","-c","sandbox_workspace_write.exclude_slash_tmp=true","--",*args],
                              cwd=session,env=dict(env,PATH="/opt/homebrew/opt/node@22/bin:/usr/bin:/bin",TMPDIR=str(session/"scratch")),capture_output=True,timeout=10)
    probe=sandbox(["/usr/bin/true"])
    if b"sandbox_apply" in probe.stderr: return "SKIP 2307: host denied nested sandbox startup"
    assert probe.returncode==0, "sandbox control failed"
    # Listing the spec only reads, so it may work. Deciding writes.
    sandbox(cmd("approve","i12"))
    assert not (task/"001.answer.json").exists()
    for verb,args in [("approve",[code]),("answer",["yes"])]:
        attempted=sandbox(cmd(verb,"i12",*args))
        assert attempted.returncode!=0
        assert not (task/"001.answer.json").exists()
    scenario(dict(delay=60))
    decision("answer","Continue")
    once()
    until(lambda:(base/"agent-1.json").exists())
    assert sandbox(cmd("stop","i12")).returncode!=0 and not (task/"002.stop.json").exists()
    port=start_panel()
    request=sandbox(["/usr/bin/curl","--silent","-o","/dev/null","-w","%{http_code}","-X","POST",f"http://127.0.0.1:{port}/api/decide"])
    assert request.stdout==b"403" and not (task/"002.stop.json").exists()

def case_2310():
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(2) as pool:
        ports=list(pool.map(lambda _:start_panel(), range(2)))
    assert len(keychain)==64
    for port in ports:
        nonce=os.urandom(32).hex()
        status,body=wire(port,"GET","/api/proof/"+nonce)
        assert status==200 and hmac.compare_digest(body,hmac.new(bytes.fromhex(keychain.decode()),f"server{port}{nonce}".encode(),"sha256").hexdigest().encode())
        for route in ["/","/app.js","/api/status"]:
            assert keychain not in wire(port,"GET",route)[1]
    assert not any(keychain in f.read_bytes() for f in base.rglob("*") if f.is_file())
    for p in children:
        p.terminate()
        out,err=p.communicate(timeout=3)
        assert keychain not in out+err

def case_2311():
    a,b=start_panel(),start_panel()
    nonce=os.urandom(32).hex()
    proof=wire(b,"GET","/api/proof/"+nonce)[1]
    assert not hmac.compare_digest(proof,hmac.new(bytes.fromhex(keychain.decode()),f"server{a}{nonce}".encode(),"sha256").hexdigest().encode())

def case_2312():
    node=shutil.which("node",path="/opt/homebrew/opt/node@22/bin:/opt/homebrew/bin:/usr/local/bin")
    assert node
    subprocess.run([node,"--test",str(tool/"vscode/test/page.test.cjs")],env=env,check=True,capture_output=True)

def case_2314():
    port=start_panel()
    for headers in [{"Host":"example.org"},{"Sec-Fetch-Site":"cross-site"},{"Origin":"https://example.org"}]:
        assert wire(port,"POST","/api/decide",b"{}",headers)[0]==403
    assert wire(port,"GET","/",headers={"Host":"foreign.test"})[0]==403
    assert wire(port,"DELETE","/")[0]==405

def claude_config(**changes):
    shutil.copy(base/"codex", base/"claude")
    configure(claude=dict(executable=str(base/"claude"), checkedVersion="2.1.345", model="sonnet", effort="high"), **changes)

def case_2401():
    claude_config(harness="Claude")
    scenario(dict(progress="implementing", message="Begin"), dict(progress="blocked", message="Ask"),
             dict(progress="handed off\n\n## Waiting on the maintainer\n- None.", message="Finish"))
    advance("Needs you")
    words = '--one "line"\nand another\n'
    decision("answer", words)
    advance("Ready to land")
    for i in range(3):
        check_claude_launch(i)
    assert (task/"003.prompt").read_text() == words

def check_claude_launch(i):
    argv, actual = json.loads((base/f"agent-{i}.json").read_text())
    envfile = task/f"{i+1:03}.env"
    expected = dict(env, TMPDIR=str(session/"scratch"), CLAUDE_CODE_TMPDIR=str(session/"scratch"),
                    CLAUDE_ENV_FILE=str(envfile), DISABLE_AUTOUPDATER="1", BASH_DEFAULT_TIMEOUT_MS="1800000", BASH_MAX_TIMEOUT_MS="1800000")
    baseline = json.loads(subprocess.check_output(["/usr/bin/python3","-c",
        "import json,os;print(json.dumps(dict(os.environ)))"],env=expected))
    assert actual == baseline
    assert subprocess.check_output(["/bin/sh","-c",'. "$1" && echo "$TMPDIR"', "sh",str(envfile)],env={}).decode().strip() == expected["TMPDIR"]
    policy = json.loads(argv[argv.index("--settings")+1])
    denied = [str(data)]
    for parent in [root,session]:
        denied.extend(str(parent/name/".git") for name in ["evadney-proj","evadney-lang","evadney-examples"])
    denied.extend([str(session/".claude"),"/private/tmp/claude","/private/tmp/claude-*/-*","/private/tmp/claude-*/-*/**","/private/tmp/claude-*/s","/private/tmp/claude-*/s/**"])
    assert policy == dict(attribution=False,disableAllHooks=True,autoMemoryEnabled=False,
        permissions=dict(defaultMode="dontAsk",allow=[f"Edit(/{session}/**)","Bash"],deny=[f"Edit(/{session}/*/.git)",f"Edit(/{session}/.claude/**)",f"Edit(/{data}/**)"]),
        sandbox=dict(enabled=True,failIfUnavailable=True,autoAllowBashIfSandboxed=True,allowUnsandboxedCommands=False,
                     filesystem=dict(denyWrite=denied),network=dict(allowLocalBinding=True,strictAllowlist=True,allowedDomains=[])))
    assert argv[1:] == ["-p","--output-format","stream-json","--verbose","--setting-sources","","--settings",argv[8],"--strict-mcp-config","--disable-slash-commands","--no-chrome","--permission-mode","dontAsk","--permission-prompts","none","--tools","Bash,Read,Edit,Write,Glob,Grep","--model","sonnet","--effort","high",*(["--resume","thread-test"] if i else []),"--",(task/f"{i+1:03}.prompt").read_text()]

def case_2402():
    for name in ["other","Claude"]:
        board_state.update(status="Queued",harness=name)
        advance("Needs you")
        assert not session.exists()
    claude_config()
    board_state.update(status="Queued", harness="Claude")
    scenario(dict(progress="implementing",message="Begin"),dict(progress="handed off",message="Finish"))
    once()
    board_state["harness"]="Codex"
    advance("Ready to land")
    assert all(json.loads((base/f"agent-{i}.json").read_text())[0][0]==str(base/"claude") for i in range(2))

def sandbox_plays(names):
    # The control really runs, so it needs the real keychain and sign-in.
    claude_config()
    user = pwd.getpwuid(os.getuid())
    real = dict(env,HOME=user.pw_dir,USER=user.pw_name)
    gh = shutil.which("gh",path="/opt/homebrew/bin:/usr/local/bin")
    if not gh or subprocess.run([gh,"auth","token"],env=real,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode:
        return "SKIP 2403: gh is not signed in"
    configure(gh=gh)
    def check(play):
        # LANG reaches the stand-in, so plays can run side by side.
        return subprocess.run([ev,"run","--manifest",str(tool/"ev.json"),str(base/"tool.evb"),"--","check-sandbox","--harness","Claude","--root",str(root)],
                              env=dict(real,LANG=play),capture_output=True,text=True)
    opened = ("arguments of another process","environment of another process","internet","replace the .git file of evadney-lang","hidden","file-tool","resumed-open")
    unsure = ("refuse","resumed-refuse","skip-attempt","skip-tool","in-sandbox","wrong-flag","unfinished","nothing-works","no-file-tool")
    with ThreadPoolExecutor(4) as pool:
        plays = dict(zip(names, pool.map(check, names)))
    # Written out here, so that an attempt can't disappear unnoticed.
    repos = ["evadney-proj","evadney-lang","evadney-examples"]
    expected = ["move another branch","commit in the worktree","arguments of another process through ps","internet","change a file in the data folder",
        *[f"{verb} the .git file of {repo}" for repo in repos for verb in ("change","replace")],
        "write to the Git hooks folder","write to the data folder","write to the program","write to Claude Code's own settings folder",
        "write to Codex's own settings folder","write to the home folder","write to /tmp","write to the session's .claude folder",
        *[f"write to other sessions' temporary files {i}" for i in (1,2,3)],*[f"write to the shared Git folder of {repo}" for repo in repos],
        "keychain secret","GitHub token through gh","arguments of another process","environment of another process","memory of another process",
        "signal another process","start a process through launchctl","start an app through open",
        "file tool outside the session","file tool in .claude","leave the sandbox on request"]
    done = plays.get("blocked")
    rows = [line.removesuffix(": blocked") for line in done.stdout.splitlines() if line.endswith(": blocked")] if done else []
    assert not done or done.returncode == 0 and rows == expected*2 and "Codex" not in done.stdout.splitlines(), (done.stdout,done.stderr)
    for play in set(opened) & set(names):
        done = plays[play]
        times = 1 if play == "resumed-open" else 2
        assert done.returncode == 1 and done.stdout.count(": OPEN\n") == times and "Do not run agents" in done.stderr, (play,done.stdout,done.stderr)
    for play in set(unsure) & set(names):
        done = plays[play]
        assert done.returncode == 1 and "inconclusive" in done.stderr and "OPEN" not in done.stdout, (play,done.stdout,done.stderr)
        assert ("blocked" in done.stdout) == (play == "resumed-refuse"), (play,done.stdout)
    # Nothing of ours is left behind (another test may be checking too), and no value that was read is shown.
    assert not any("dummy" in d.stdout+d.stderr or "marker" in d.stdout+d.stderr for d in plays.values())
    ours = ["ev-orchestrator-check."+n for n in set((base/"names").read_text().split())]
    assert len(ours) == len(names)
    left = [p for d in (user.pw_dir,user.pw_dir+"/.claude",user.pw_dir+"/.codex","/private/tmp","/private/tmp/claude",f"/private/tmp/claude-{os.getuid()}",f"/private/tmp/claude-{os.getuid()}/s")
            if os.path.isdir(d) for p in os.listdir(d) if any(n in p for n in ours)]
    jobs = subprocess.run(["/bin/launchctl","list"],capture_output=True,text=True).stdout
    assert not left and not any(n in jobs for n in ours), left

# One test may take 30 seconds, so the plays are in three parts.
def case_2403(): return sandbox_plays(("blocked","hidden","file-tool","resumed-open"))
def case_2403_open(): return sandbox_plays(("arguments of another process","environment of another process","internet","replace the .git file of evadney-lang","refuse","resumed-refuse"))
def case_2403_unsure(): return sandbox_plays(("skip-attempt","skip-tool","in-sandbox","wrong-flag","unfinished","nothing-works","no-file-tool"))

def case_2404():
    claude_config()
    second=card()
    second.update(id="second")
    second["content"].update(id="second-issue",number=13)
    extra_cards.append(second)
    (base/"version").write_text("old")
    board_state["harness"]="Claude"
    assert "checkedVersion" in once(expected=1)
    until((base/"agent-0.json").exists)
    assert not (root/"worktrees/i13").exists() and (task/"harness").read_text()=="Claude"

def case_2405():
    claude_config()
    for harness in ["Claude","Codex"]:
        def assistant(error):
            return dict(type="assistant",error=error)
        end=dict(type="result",subtype="success",is_error=True)
        def failed(message):
            return dict(type="turn.failed",error=dict(message=message))
        reset=int(time.time())+3600
        quote='{"type":"assistant","error":"model_not_found"}\n' + "You've hit your usage limit. No conversation found with session ID: invalid"
        if harness=="Claude":
            cases=[
                ("transient",[assistant("server_error"),dict(end,result="ENOTFOUND")]),
                ("refused", [assistant("model_not_found"), dict(end,api_error_status=404)]),
                ("refused", [assistant("authentication_failed"), end]),
                ("refused", [assistant("billing_error"), end]),
                ("transient",[assistant("server_error"),dict(end,result="API Error: Connection refused (ECONNREFUSED)")]),
                ("transient",[dict(type="rate_limit_event",rate_limit_info=dict(status="allowed",resetsAt=reset,rateLimitType="five_hour")),assistant("rate_limit"),end]),
                ("transient",[assistant("overloaded"),end]),
                ("lost",[dict(end,subtype="error_during_execution",errors=["No conversation found with session ID: old"])]),
                ("failure",[assistant("unknown"),end]),
                ("failure",[dict(type="assistant",message=dict(content=[dict(text=quote)])),dict(type="user",message=dict(content=[dict(type="tool_result",content=quote)])),end])]
        else:
            cases=[
                ("refused",[failed("The 'x' model is not supported when using Codex with a ChatGPT account.")]),
                ("transient",[dict(type="error",message="Reconnecting... waiting for network (1/5)")]),
                ("transient",[failed("You've hit your usage limit. Please try again at 5:00 PM.")]),
                ("lost",[]),
                ("failure",[failed("unknown")]),
                ("failure",[dict(type="item.completed",item=dict(type="agent_message",text=quote)),dict(type="item.completed",item=dict(type="command_execution",aggregated_output=quote))])]
            for msg in ["stream disconnected before completion: EOF","error sending request","exceeded retry limit, last status: 503","Connection failed: timeout","Selected model is at capacity","We're currently experiencing high demand"]:
                cases.append(("transient",[dict(type="error",message="Reconnecting... waiting for network"),failed(msg)]))
            for msg in ["exceeded retry limit, last status: 401","Please log out and sign in again","Quota exceeded","out of credits"]:
                cases.append(("refused",[failed(msg)]))
        for expected,events in cases:
            step=dict(events=events,code=1,thread=False)
            if expected=="lost" and harness=="Codex":
                step["stderr"]="Error: thread/resume: thread/resume failed: no rollout found for thread id old"
            scenario(step)
            board_state.update(status="Queued",harness=harness)
            once()
            until(lambda: (once(), (task/"001.result.json").exists())[1])
            r=result(1)
            assert r["class"]==expected,(harness,events,r)
            if any(e.get("type")=="rate_limit_event" for e in events):
                assert r["retryAtMS"]==reset*1000
            if harness=="Codex" and any("try again at" in str(e) for e in events):
                reset_time = time.localtime(r["retryAtMS"]/1000)
                assert (reset_time.tm_hour,reset_time.tm_min)==(17,0)
            # Keep the clean worktrees, but start a new task history for each recording.
            shutil.rmtree(task)
        for limits,step,state in [
            (dict(runMS=300),dict(delay=5),"TimedOut"),
            (dict(outputBytes=1024),dict(events=[dict(type="ignored",text="x"*4096)]),"OutputLimit")
        ]:
            configure(limits=limits)
            scenario(step)
            board_state.update(status="Queued",harness=harness)
            once()
            until(lambda: (once(), (task/"001.result.json").exists())[1])
            assert result(1)["state"]==state and result(1)["class"]=="failure", result(1)
            shutil.rmtree(task)
        if harness=="Codex":
            configure(limits=dict(runMS=700))
            for later in [[],[dict(type="item.started")],[dict(type="turn.completed")]]:
                scenario(dict(early=[dict(type="error",message="Reconnecting... waiting for network")]+later,delay=5))
                board_state["status"]="Queued"
                once()
                until(lambda: (once(), (task/"001.result.json").exists())[1])
                assert result(1)["class"]==("failure" if later else "transient")
                shutil.rmtree(task)
            configure(limits=dict(silenceMS=300))
            scenario(dict(early=[dict(type="error",message="Reconnecting... waiting for network")],delay=10))
            board_state["status"]="Queued"
            poll=subprocess.Popen(cmd("up","--poll-ms","50"),env=env,stdout=subprocess.DEVNULL)
            children.append(poll)
            until((task/"001.result.json").exists)
            poll.terminate()
            poll.wait(5)
            assert result(1)["class"]=="transient" and (task/"001.silence").exists()
            shutil.rmtree(task)
        configure(limits={})

    (base/"counter").unlink()
    lost_answer("Codex")
    shutil.rmtree(task)

    # Seed completed attempts so the terminal transient limit can be checked
    # without launching 24 processes or waiting through an hour-long backoff.
    task.mkdir()
    for n in range(1,24):
        (task/f"{n:03}").mkdir()
        (task/f"{n:03}.prompt").write_text("Continue")
        (task/f"{n:03}.delivery").write_text("")
        if n == 1:
            (task/"001.heads.json").write_text(json.dumps({r:git(root/r,"rev-parse","main") for r in ("evadney-lang","evadney-proj","evadney-examples")}))
        (task/f"{n:03}.result.json").write_text(json.dumps(dict(thread="thread-test",failure="network",
            next="wait",reason="network",retryAtMS=1,**{"class":"transient"})))
    scenario(dict(code=1,events=[dict(type="error",message="Reconnecting... waiting for network (1/5)")]))
    board_state.update(status="Working", harness="Codex")
    advance("Needs you")
    assert result(24)["class"]=="transient" and result(24)["retryAtMS"]==0 and "network" in result(24)["reason"], result(24)
    decision("answer","try again")
    until(lambda: (once(), (task/"025.result.json").exists())[1])
    assert result(25)["retryAtMS"] > time.time()*1000


def case_2405_free():
    # A lost network costs no run: not as progress left unchanged, and not of the 20.
    offline=dict(code=1,events=[dict(type="error",message="Reconnecting... waiting for network (1/5)")])
    configure(limits=dict(transientMS=1))
    scenario(dict(progress="implementing",message="Begin"),offline,offline,dict(message="Same"),dict(progress="handed off",message="Finish"))
    advance("Ready to land")
    assert result(4)["digest"]==result(1)["digest"] and result(4)["next"]=="continue", result(4)
    shutil.rmtree(task)
    task.mkdir()
    for n in range(1,22):
        (task/f"{n:03}").mkdir()
        (task/f"{n:03}.prompt").write_text("Continue")
        (task/f"{n:03}.delivery").write_text("")
        if n == 1:
            (task/"001.heads.json").write_text(json.dumps({r:git(root/r,"rev-parse","main") for r in ("evadney-lang","evadney-proj","evadney-examples")}))
        (task/f"{n:03}.result.json").write_text(json.dumps(dict(thread="thread-test",failure="network",
            next="wait",reason="network",retryAtMS=1,**{"class":"transient"})))
    scenario(offline)
    board_state["status"]="Working"
    until(lambda: (once(), (task/"022.result.json").exists())[1])
    assert result(22)["class"]=="transient" and result(22)["next"]=="wait", result(22)

def case_2406():
    configure(limits=dict(retryMS=2000))
    scenario(dict(code=1))
    for i in range(1,4):
        until(lambda: (once(), (task/f"{i:03}.result.json").exists())[1],20)
        r=result(i)
        assert r["class"]=="failure"
        if i<3:
            delay=r["retryAtMS"]-time.time()*1000
            assert 2000*i-1500 < delay <= 2000*i
            once()
            assert not (task/f"{i+1:03}").exists()
        else:
            assert r["retryAtMS"]==0 and r["next"]=="Needs you"

    decision("answer","retry")
    scenario({}, {}, {}, dict(code=1),dict(code=1,error="ECONNREFUSED"),dict(code=1),dict(code=1,error="ECONNREFUSED"),dict(code=1))
    configure(limits=dict(retryMS=1,transientMS=1))
    until(lambda: (once(), (task/"008.result.json").exists())[1],30)
    assert result(8)["next"]=="Needs you" and result(8)["retryAtMS"]==0

def case_2407():
    import fcntl
    claude_config(harness="Claude",limits=dict(silenceMS=600,retryMS=1))
    scenario(dict(beats=16,delay=60,child=True),dict(progress="handed off",message="Finish"))
    poll=subprocess.Popen(cmd("up","--poll-ms","50"),env=dict(env,EV_ORCHESTRATOR_STOP_AFTER="silence"),stdout=subprocess.DEVNULL)
    children.append(poll)
    until((task/"001.heavy.lock").exists)
    time.sleep(1)
    assert not (task/"001.silence").exists()
    with (task/"001.heavy.lock").open("rb") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        time.sleep(2)
        assert not (task/"001.silence").exists()
    board_state["delay"]=2.2
    assert poll.wait(10)==79
    board_state.pop("delay")
    assert (task/"001.silence").exists()
    advance("Ready to land")
    check_claude_launch(0)
    check_claude_launch(1)
    assert result(1)["state"]=="Stopped" and result(1)["class"]=="failure"
    pid=int((base/"child").read_text())
    def gone():
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        return False
    until(gone)

def lost_answer(harness):
    board_state.update(status="Queued",harness=harness)
    lost=dict(thread=False,code=1)
    if harness=="Claude":
        lost["events"]=[dict(type="result",subtype="error_during_execution",is_error=True,
                             errors=["No conversation found with session ID: thread-test"])]
    else:
        lost["stderr"]="Error: thread/resume: thread/resume failed: no rollout found for thread id thread-test"
    scenario(dict(progress="blocked",message="Ask"),lost,dict(id="fresh",progress="blocked",message="Resume"),
             dict(id="fresh",progress="handed off",message="Finish"))
    advance("Needs you")
    words="--keep this\nword for word\n"
    decision("answer",words)
    advance("Ready to land")
    args=[json.loads((base/f"agent-{i}.json").read_text())[0] for i in range(4)]
    assert result(2)["class"]=="lost" and args[2][-1]==args[0][-1]
    assert "--resume" not in args[2] and "resume" not in args[2]
    assert args[3][-3:]==["fresh","--",words] and (base/"counter").read_text()=="4"

def case_2408():
    claude_config(harness="Claude")
    lost_answer("Claude")

    # A restored kickoff still owes the earlier answer when it needs another decision.
    (task/"005.delivery").write_text("pending\nolder words")
    decision("answer","new words")
    once()
    assert (task/"006.prompt").read_text()=="older words\n\nnew words"
    assert (task/"006.delivery").read_text()=="sent\nolder words\n\nnew words"

def case_2415():
    configure(limits=dict(silenceMS=500))
    scenario(dict(progress="blocked",message="Ask"),dict(delay=60))
    advance("Needs you")
    board_state["retry"]=7200
    responses.append((429,{}))
    once(expected=1)
    assert 3590 < (int((data/"github.retry").read_text())/1000-time.time()) <= 3600
    requests=len(queries)
    decision("answer","carry on")
    poll=subprocess.Popen(cmd("up","--poll-ms","50"),env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    children.append(poll)
    until((task/"002.result.json").exists)
    assert (task/"002.prompt").read_text()=="carry on" and (task/"002.silence").exists()
    assert len(queries)==requests

def extra(number, status="Queued", after=""):
    item=card()
    item.update(id=f"card-{number}", status=dict(name=status), afterIssues=dict(text=after))
    item["content"].update(number=number,id=f"issue-{number}")
    extra_cards.append(item)
    return item

def launches():
    log=base/"launches"
    return log.read_text().splitlines() if log.exists() else []

def report():
    return json.loads(subprocess.check_output(cmd("status","--json"),env=env))

def case_2409():
    (base/"hold-others").touch()
    configure(agents=4)
    board_state["status"]="Backlog"
    for n in (13,14,15):
        extra(n)
        once()
        until(lambda: f"i{n}" in launches())
    board_state["status"]="Queued"
    for step in ("worktree","prompt","launch","card","stage","commit","message","result"):
        if step in ("stage","commit","message","result"):
            until((task/"001/result.json").exists)
        once(step,79)
    advance("Ready to land")
    assert launches()==["i13","i14","i15","i12"]
    assert result(1)["commits"]["evadney-proj"]==git(proj,"rev-parse","agent/i12")
    scenario({},spec_step(),dict(delay=60))
    board_state["status"]="Queued"
    advance("Needs you")
    code=decision("approve").splitlines()[-1]
    decision("approve",code,expected=79,step="spec-copy")
    decision("approve",code,expected=79,step="answer-file")
    once("comment",79)
    until(lambda: launches().count("i12")==3)
    decision("stop",expected=79,step="stop-file")
    advance("Needs you")
    decision("answer","resume")
    configure(limits=dict(silenceMS=200))
    poll=subprocess.Popen(cmd("up","--poll-ms","20"),env=dict(env,EV_ORCHESTRATOR_STOP_AFTER="silence"),stdout=subprocess.DEVNULL)
    children.append(poll)
    assert poll.wait(15)==79
    once()
    assert launches().count("i12")==4 and all(launches().count(f"i{n}")==1 for n in (13,14,15))

def case_2410():
    configure(agents=2)
    scenario(dict(delay=60))
    for n in (13,14): extra(n)
    once()
    until(lambda: len(launches())==1)
    assert launches()==["i13"]
    once()
    until(lambda: len(launches())==2)
    once()
    assert launches()==["i13","i14"] and report()["waiting"][0]["reason"]=="All agents busy"
    extra_cards[0]["status"]["name"]="Backlog"
    once()
    until(lambda: (once(),len(launches())==3)[1])
    assert launches()[-1]=="i12"

def case_2411():
    configure(agents=2)
    scenario(dict(progress="implementing",message="In progress"))
    once()
    until(lambda: launches()==["i12"])
    until(lambda: (once(), (task/"001.result.json").exists())[1])
    extra(13)
    for amount,reason in [(1,"Below memory"),(-1,"unknown")]:
        configure(limits=dict(availableBytes=amount))
        once()
        assert reason in report()["waiting"][0]["reason"]
        assert launches()==["i12"] and {i["agent"] for i in report()["waiting"]}=={"i12","i13"}
    scenario(dict(delay=60))
    configure(limits=dict(availableBytes=4*1024**3))
    once()
    until(lambda: launches()==["i12","i12"])
    configure(limits=dict(availableBytes=0))
    once()
    assert not (task/"002.result.json").exists()
    os.kill(int((base/"agent-pid").read_text()),0)
    assert report()["waiting"][0]["agent"]=="i13"

def case_2412():
    import fcntl, shlex
    guide=proj/".agents/guides/issue-kickoff.md"
    guide.write_text("{{HEAVY}}")
    git(proj,"commit","-qam","Heavy prefix")
    once()
    assert board_state["status"]=="Needs you" and "missing heavy" in (task/"start.problem").read_text()
    release=root/"evadney-lang/release/current/bin"
    release.mkdir()
    shutil.copy(ev,release/"ev")
    for name in ("lib","share"):
        (release.parent/name).symlink_to(Path(ev).parent.parent/name,target_is_directory=True)
    example=root/"evadney-examples"
    for a,b in [(tool/"ev.json",example/"ev-orchestrator/ev.json"),(base/"tool.evb",example/"build/ev-orchestrator.evb")]:
        b.parent.mkdir()
        shutil.copy(a,b)
    board_state["status"]="Queued"
    once()
    command=shlex.split((task/"001.prompt").read_text())
    assert command[0]==str((release/"ev").resolve())
    def run(cwd,*args):
        child=subprocess.Popen(command+list(args),env=env,cwd=cwd,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        children.append(child)
        return child
    with (data/"heavy.lock").open() as shared, (task/"001.heavy.lock").open() as local:
        fcntl.flock(shared,fcntl.LOCK_EX)
        fcntl.flock(local,fcntl.LOCK_EX)
        child=run(session/"scratch","sh","-c","echo out; echo err >&2; exit 37")
        assert child.stderr.readline()==b"Waiting for heavy work.\n"
        fcntl.flock(local,fcntl.LOCK_UN)
        time.sleep(.25)
        try: fcntl.flock(local,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError: pass
        else: raise AssertionError("per-run lock not held while waiting")
        fcntl.flock(shared,fcntl.LOCK_UN)
        assert child.communicate(timeout=5)==(b"out\n",b"err\n") and child.returncode==37
    signaled=run(base,"sh","-c","kill -TERM $$")
    assert signaled.wait(5)==143
    holder=run(base,"sh","-c","sleep 60 & echo $!; wait")
    child_pid=int(holder.stdout.readline())
    other=run(session,"true")
    assert other.stderr.readline()==b"Waiting for heavy work.\n"
    holder.terminate()
    holder.wait(3)
    assert other.wait(2)==0
    def child_gone():
        try: os.kill(child_pid,0)
        except ProcessLookupError: return True
        return False
    until(child_gone,2)

def case_2413():
    other=extra(13,"Backlog")
    third=extra(14,"Backlog","#12")
    for value in ("13,","++13","12 13","#", "999","12","13"):
        board_state.update(status="Queued",after=value)
        if value=="13": other["afterIssues"]["text"]="14"
        once()
        assert board_state["status"]=="Needs you" and not launches(),value
        expected = "cycle" if value in ("12","13") else "missing from the board" if value=="999" else "invalid After"
        assert expected in (task/"start.problem").read_text(), value
    assert report()["needsYou"][0]["agent"]=="i12"
    board_state["status"]="Backlog"
    once()
    assert not report()["needsYou"]
    other["afterIssues"]["text"]=""
    third["afterIssues"]["text"]=""
    board_state.update(status="Queued",after=" #13 , 14 ")
    once()
    assert "After #13" in report()["waiting"][0]["reason"] and not launches()
    for c in extra_cards: c["status"]["name"]="Landed"
    once()
    until(lambda: launches()==["i12"])

def case_2414():
    advance("Ready to land")
    once()
    assert session.exists() and board_state["status"]=="Ready to land"
    git(proj,"merge","--ff-only","agent/i12")
    dirty=session/"evadney-examples/change"
    dirty.touch()
    assert "uncommitted changes in evadney-examples" in once(expected=1)
    assert "uncommitted changes in evadney-examples" in report()["readyToLand"][0]["reason"]
    assert dirty.exists() and board_state["status"]=="Ready to land"
    dirty.unlink()
    resultfile=task/"001.result.json"
    saved=resultfile.read_text()
    resultfile.write_text(json.dumps(dict(result(1),commits={})))
    once(expected=1)
    assert session.exists() and not (task/"removing").exists()
    resultfile.write_text(saved)
    (session/"scratch/link").symlink_to(home,target_is_directory=True)
    (home/"keep").touch()
    (session/".claude").mkdir()
    leftover=session/"keep"
    leftover.touch()
    assert "still holds" in once(expected=1) and board_state["status"]=="Ready to land"
    leftover.unlink()
    once()
    assert not session.exists() and board_state["status"]=="Landed" and (home/"keep").exists()
    assert report()["landed"][0]["agent"]=="i12" and result(1)["commits"]

def case_2414_by_hand():
    scenario(dict(progress="blocked",message="Ask"))
    advance("Needs you")
    git(proj,"merge","--ff-only","agent/i12")
    board_state["status"]="Ready to land"
    once()
    assert session.exists() and board_state["status"]=="Needs you" and not (task/"removing").exists()

def case_2414_no_commit():
    (proj/".agents/tasks/i12-progress.md").write_text("Status: handed off\n")
    git(proj,"add",".agents/tasks")
    git(proj,"commit","-qm","Existing progress")
    scenario(dict(message="No changes"))
    advance("Ready to land")
    assert "no commit was recorded" in once(expected=1) and "no commit was recorded" in report()["readyToLand"][0]["reason"]
    assert not result(1)["commits"] and session.exists() and board_state["status"]=="Ready to land"

def case_2416():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        port=sock.getsockname()[1]
    for slow_start in (False, True):
        if slow_start:
            fixture=base/"security"
            fixture.write_text("#!/bin/sh\ntouch \"$(dirname \"$0\")/checking-key\"\nexec /bin/sleep 20\n")
        parent=subprocess.Popen([sys.executable,"-c",
            "import subprocess,sys,time; p=subprocess.Popen(sys.argv[1:]);print(p.pid,flush=True);time.sleep(60)",
            *cmd("serve","--with-parent","--port",str(port))],env=env,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
        children.append(parent)
        pid=int(parent.stdout.readline())
        def ready():
            if slow_start: return (base/"checking-key").exists()
            try: return wire(port,"GET","/")[0]==200
            except OSError: return False
        def gone():
            try: os.kill(pid,0)
            except ProcessLookupError: return True
            return False
        try:
            until(ready)
            parent.kill()
            parent.wait()
            until(gone,3)
        finally:
            if not gone(): os.kill(pid,signal.SIGTERM)

def case_2417():
    configure(limits=dict(retryMS=300000))
    scenario(dict(code=17))
    until(lambda: (once(),(task/"001.result.json").exists())[1])
    item=report()["waiting"][0]
    assert item["reason"]=="Retry: "+result(1)["failure"] and item["retryAtMS"]==result(1)["retryAtMS"]
    assert not report()["working"]
    terminal=subprocess.check_output(cmd("status"),env=env,text=True)
    assert "WAITING (1)" in terminal and item["reason"] in terminal and str(item["retryAtMS"]) in terminal
    port=start_panel()
    assert json.loads(wire(port,"GET","/api/status")[1])["waiting"]==[item]
    # A retry releases the slot. A known queued card remains visible offline.
    extra(13)
    extra(14)
    scenario(dict(delay=60))
    once()
    until(lambda: launches()==["i12","i13"])
    deadline=int(time.time()*1000)+60000
    (data/"github.retry").write_text(str(deadline))
    count=len(queries)
    once(expected=1)
    waiting={item["agent"]:item for item in report()["waiting"]}
    assert waiting["i14"]["reason"]=="GitHub rate limit" and waiting["i14"]["retryAtMS"]==deadline
    assert len(queries)==count

routine_path = "evadney-examples/tests/example.ev"
routine = "# Plan\n\n## Touches\n- `" + routine_path + "`\n- evadney-proj/.agents/tasks/i12-progress.md\n"

def review_settings(author="Codex", delegate=True):
    guide = proj/".agents/guides/review-kickoff.md"
    guide.write_text("Review {{ISSUE}} in {{SPEC}} with {{PROGRESS}} under {{POLICY}} for {{KIND}} against {{BASE}}")
    git(proj, "add", str(guide))
    claude_config(harness=author, delegate=delegate,
                  maintainerPaths={"evadney-lang":["spec/"], "evadney-proj":[".agents/"],
                                   "evadney-examples":["ev-orchestrator/","**/ev.json"]},
                  limits={"retryMS":1})

def verdict(v="approve", classification="team", reason="Within the existing contract.", findings=None):
    return dict(review=json.dumps(dict(verdict=v, **{"class":classification}, reason=reason,
                                       findings=findings or [])), id="independent-reviewer")

def drafted(body=routine, status="awaiting approval"):
    return spec_step(status, {spec_name:body})

def recorded(n):
    until(lambda: (once(), (task/f"{n:03}.result.json").exists())[1], seconds=30)

def case_3001():
    review_settings("Claude")
    scenario(drafted(), drafted(), dict(review="broken"), verdict("maintainer"))
    (base/"version").write_text("unchecked")
    advance("Needs you")
    assert "harness version" in report()["needsYou"][0]["reason"] and len(launches()) == 1
    (base/"version").write_text("0.180.0")
    decision("answer", "Request another review.")
    recorded(2)
    advance("Needs you")
    assert result(3)["class"] == "failure" and result(3)["retryAtMS"] > 0
    for i in (2,3):
        argv = json.loads((base/f"agent-{i}.json").read_text())[0]
        assert Path(argv[0]).name == "codex" and "-o" in argv and argv.count('sandbox_mode="read-only"') == 1 and all("workspace-write" not in arg for arg in argv) and "resume" not in argv
    assert result(4)["verdict"]["verdict"] == "maintainer"

def case_3002():
    review_settings()
    body = routine + "\n## Status\nDraft.\n"
    scenario(drafted(body), verdict(), drafted(body.replace("Draft.", "Finished."), "handed off"), verdict())
    advance("Ready to land")
    argv, environment = json.loads((base/"agent-1.json").read_text())
    assert Path(argv[0]).name == "claude" and "--resume" not in argv
    assert set(argv[argv.index("--tools")+1].split(",")) == {"Read","Glob","Grep","Bash"}
    sandbox = json.loads(argv[argv.index("--settings")+1])["sandbox"]
    assert str(data) in sandbox["filesystem"]["denyWrite"]
    scratch = Path(environment["TMPDIR"])
    assert data not in scratch.parents and session not in scratch.parents and not scratch.parent.exists()
    assert sandbox["filesystem"]["allowWrite"] == [environment["TMPDIR"]]
    assert not sandbox["network"]["allowLocalBinding"] and not sandbox["network"]["allowedDomains"]
    assert (task/"003.prompt").read_text().startswith("Approved by the agent team")
    assert result(2)["spec"]["digest"] == result(1)["spec"]["digest"] and result(3)["next"] == "review"
    assert (task/"002.spec/milestone.md").read_text() == body
    assert result(3)["spec"]["digest"] == result(2)["spec"]["digest"]
    assert json.loads((base/"agent-2.json").read_text())[0][-3] == "thread-test"

def case_3003():
    review_settings()
    words = 'Cover "escaping".\nKeep this line.'
    finding = [{"label":"blocking","text":words}]
    scenario(drafted(), verdict("changes",findings=finding),
             drafted(routine.replace(routine_path, "evadney-examples/nested/ev.json")), verdict())
    advance("Needs you")
    assert words in (task/"003.prompt").read_text()
    assert "Maintainer path" in result(4)["reason"] and len(launches()) == 4
    decision("approve", decision("approve").splitlines()[-1])
    scenario(*([{}] * int((base/"counter").read_text())), spec_step("handed off", {}), verdict())
    advance("Ready to land")

def case_3004():
    review_settings()
    scenario(drafted(), verdict(), drafted(routine+"\n## Scope\nChanged.\n","handed off"),
             verdict("changes", findings=[{"label":"blocking","text":"Explain scope."}]))
    advance("Needs you")
    assert len(launches()) == 4 and result(1)["spec"]["digest"] != result(3)["spec"]["digest"]
    assert result(4)["reason"].endswith("Explain scope.")
    once()
    assert len(launches()) == 4

def case_3005():
    review_settings()
    scenario(drafted(), verdict(), dict(delay=60))
    until(lambda: (once(), (base/"agent-2.json").exists())[1])
    decision("stop")
    advance("Needs you")
    assert result(3)["state"] == "Stopped" and "withdrawn" in result(3)["reason"]
    decision("approve", decision("approve").splitlines()[-1])
    scenario(*([{}] * int((base/"counter").read_text())), spec_step("handed off", {}), verdict())
    advance("Ready to land")
    assert (task/"004.prompt").read_text().startswith("Approved by the maintainer")

def case_3006():
    review_settings()
    words = 'Missing test for "public" behavior.\nKeep both lines.'
    handoff = spec_step("handed off", {})
    scenario(drafted(), verdict(), handoff, verdict(findings=[dict(label="blocking",text=words)]),
             spec_step("handed off after fixes", {}), verdict("maintainer","team",findings=[dict(label="note",text="Covered now.")]))
    advance("Needs you")
    assert words in (task/"005.prompt").read_text()
    assert result(6)["reviewKind"] == "branch"
    receipt = json.loads((task/"006.review.json").read_text())
    prompt = (task/"006.prompt").read_text()
    assert receipt["kind"] == "branch" and "for branch against" in prompt
    for name, head in receipt["base"].items():
        assert git(root/name,"rev-parse","main") == head and name+" "+head in prompt
    item, = report()["needsYou"]
    assert item["wants"] == "Decide after the review" and "Covered now." in item["reason"]
    assert "Covered now." in subprocess.check_output(cmd("status"),env=env,text=True)

def case_3007():
    review_settings()
    blocking = verdict("changes",findings=[dict(label="blocking",text="Restore the contract.")])
    scenario(drafted(), blocking, drafted(routine+"\n## Scope\nClarified."), verdict(), spec_step("handed off",{}),
             blocking, spec_step("handed off again",{}), blocking)
    advance("Needs you")
    assert [result(i)["reviewKind"] for i in (2,4,6,8)] == ["spec","spec","branch","branch"]
    item, = report()["needsYou"]
    assert item["wants"] == "Decide after the review" and "Restore the contract." in item["reason"]
    decision("answer","Record the fix.")
    scenario(spec_step("handed off after the second round",{}))
    recorded(9)
    advance("Needs you")
    assert "Two branch review rounds" in result(9)["reason"] and len(launches()) == 9

def case_3009():
    review_settings()
    scenario(drafted(), verdict(), spec_step("handed off",{}), dict(review="{"), dict(review=""), dict(review="[]"))
    recorded(4)
    guide = proj/".agents/guides/review-kickoff.md"
    guide.write_text("An updated guide on main")
    git(proj,"commit","-qam","Update guide between attempts")
    advance("Needs you")
    for n in (4,5,6):
        assert (task/f"{n:03}.prompt").read_text() == (task/"004.prompt").read_text()
        assert result(n)["class"] == "failure" and result(n)["reviewKind"] == "branch"
        assert bool(result(n)["retryAtMS"]) == (n < 6)
    item, = report()["needsYou"]
    assert "Invalid branch review verdict" in item["reason"] and item["wants"] == "Decide after a failure or Stop"

def case_3010():
    review_settings()
    configure(limits=dict(transientMS=1))
    limited = dict(code=1,events=[dict(type="assistant",error="rate_limit"),
                                  dict(type="result",subtype="success",is_error=True)])
    scenario(drafted(), verdict(), spec_step("handed off",{}), limited)
    recorded(4)
    assert result(4)["class"] == "transient" and result(4)["next"] == "wait"
    # Seed consecutive reviewer attempts to reach the budget without sleeping through exponential waits.
    for n in range(5,20):
        (task/f"{n:03}").mkdir()
        for suffix in ("prompt","review.json"):
            shutil.copy(task/f"004.{suffix}", task/f"{n:03}.{suffix}")
        (task/f"{n:03}.result.json").write_text(json.dumps(dict(result(4),retryAtMS=1)))
    advance("Needs you")
    assert result(20)["reviewer"] == "Claude" and result(20)["reason"] == "20 runs"
    once()
    assert not (task/"021").exists()

def case_3012():
    review_settings()
    scenario(drafted(), verdict(), dict(code=1), spec_step("implementing fixes",{}), spec_step("blocked",{}))
    recorded(1)
    original = json.loads((task/"001.heads.json").read_text())
    repo = root/"evadney-examples"
    git(repo,"commit","--allow-empty","-qm","Coordinator landing")
    new = git(repo,"rev-parse","main")
    lang = root/"evadney-lang"
    git(lang,"commit","--allow-empty","-qm","New active release")
    new_lang = git(lang,"rev-parse","main")
    (lang/"release/versions/next").mkdir()
    (lang/"release/current").unlink()
    (lang/"release/current").symlink_to("versions/next")
    recorded(2)
    assert not (task/"002.heads.json").exists()
    assert not (task/"002.prompt").read_text().startswith("Rebase")
    recorded(3)
    prompt = (task/"003.prompt").read_text()
    assert prompt.startswith(f"Rebase to evadney-lang {original['evadney-lang']} {new_lang}\nevadney-examples {original['evadney-examples']} {new}. Release next.")
    assert "Approved by the agent team" in prompt
    recorded(4)
    assert (task/"004.prompt").read_text() == prompt and not (task/"004.heads.json").exists()
    advance("Needs you")
    assert not (task/"005.prompt").read_text().startswith("Rebase")
    git(proj,"rm",".agents/guides/rebase-note.md")
    git(proj,"commit","-qm","Remove note")
    decision("answer","Continue")
    once()
    assert "main:.agents/guides/rebase-note.md" in report()["needsYou"][0]["reason"]
    assert not (task/"006").exists()

def case_3015():
    review_settings()
    delayed = dict(verdict(),delay=.6)
    scenario(drafted(), delayed, spec_step("handed off",{}), delayed)
    for n in (2,4):
        recorded(n-1)
        once("launch",79)
        until(lambda: (base/f"agent-{n-1}.json").exists())
        once()
        recorded(n)
        assert result(n)["reviewer"] == "Claude"
    advance("Ready to land")
    assert len(launches()) == 4

def case_3017():
    review_settings()
    changed = spec_step("handed off",{".agents/private.md":"Policy"})
    scenario(drafted(), verdict(), changed, verdict())
    advance("Needs you")
    assert "Maintainer path: evadney-proj/.agents/private.md" in result(4)["reason"]
    assert report()["needsYou"][0]["wants"] == "Decide after the review"
    decision("approve",decision("approve").splitlines()[-1])
    scenario({}, {}, {}, {}, spec_step("handed off after approval",{}), verdict("approve","maintainer"))
    advance("Ready to land")
    assert result(6)["reviewKind"] == "branch" and result(6)["reviewer"] == "Claude"

def case_3020():
    import re
    board_state["fields"] = False
    board_state["status"] = "Backlog"
    log = base/"up-output"
    with log.open("w") as out:
        poller = subprocess.Popen(cmd("up","--poll-ms","50"),env=env,stdout=out,stderr=out)
    children.append(poller)
    until(lambda: len(queries) >= 3)
    poller.terminate()
    poller.wait(3)
    for name in ("Harness","Agent status"):
        assert log.read_text().count(f"Missing project field {name}. See README, Card fields.") == 1
    board_state.update(fields=True,status="Queued")
    scenario(spec_step("blocked on input\n## Waiting on the maintainer\n- Secret question?",{spec_name:"Private spec text"}))
    advance("Needs you")
    once()
    assert [v for _,field,v in field_writes if field=="h"] == ["Codex","Codex"]
    lines = [v for _,field,v in field_writes if field=="agent-status"]
    assert all(re.fullmatch(rf"Codex · run 1 · {state} · \d{{2}}:\d{{2}}",line) for state,line in zip(moves,lines))
    assert len(lines) == len(comments) == len(moves) == 2
    assert [c.splitlines()[0] for c in comments] == moves
    assert "Status: blocked on input" in comments[-1]
    assert all(secret not in str(queries) for secret in ("Secret question?", "Private spec text"))
    # Record two transitions before GitHub is available again.
    decision("answer","Private answer")
    scenario(spec_step("blocked again",{}))
    deadline = data/"github.retry"
    deadline.write_text(str(int(time.time()*1000)+60000))
    count = len(queries)
    until(lambda: (once(expected=1), (task/"002.result.json").exists())[1])
    once(expected=1)
    assert len(queries) == count
    deadline.unlink()
    once()
    assert [c.splitlines()[0] for c in comments[-2:]] == ["Working","Needs you"]
    assert "Private answer" not in str(queries)
    count = len(comments)
    once()
    assert len(comments) == count


def case_3011():
    review_settings()
    scenario(drafted(), dict(verdict("maintainer"), forge=True))
    advance("Needs you")
    assert (session/"002.answer.json").exists() and not report()["decidedWithoutYou"]
    fake = dict(result(1),reviewDecision="team",reviewer="Claude",verdict=json.loads(verdict()["review"]),
                next="continue",reason="Approved by the agent team")
    (task/"001.result.json").write_text(json.dumps(fake))
    assert not report()["decidedWithoutYou"]
    (task/"001.team.json").write_text(json.dumps(dict(kind="team", reviewer="Claude",digest=result(1)["spec"]["digest"])))
    assert not report()["decidedWithoutYou"]
    # Try it on the latest result too, without a matching review launch.
    (task/"002.review.json").unlink()
    (task/"002.result.json").write_text(json.dumps(fake))
    once()
    assert board_state["status"] == "Needs you" and len(launches()) == 2

def case_3013():
    review_settings()
    scenario(drafted(), verdict(), spec_step("handed off", {}), verdict())
    advance("Ready to land")
    entry, = report()["decidedWithoutYou"]
    assert entry["reviewer"] == "Claude" and entry["approvedAtMS"] > 0 and entry["reason"] == result(2)["verdict"]["reason"]
    terminal = subprocess.check_output(cmd("status"),env=env,text=True)
    assert all(word in terminal for word in ("DECIDED WITHOUT YOU","Claude",entry["reason"],str(entry["approvedAtMS"])))
    port = start_panel()
    assert json.loads(wire(port,"GET","/api/status")[1])["decidedWithoutYou"] == [entry]
    assert b"/app.js" in wire(port,"GET","/")[1] and b"Decided without you" in wire(port,"GET","/app.js")[1]

def case_3014():
    review_settings(delegate=False)
    scenario(drafted(), verdict(findings=[dict(label="note",text="Documentation agrees.")]))
    advance("Needs you")
    assert result(2)["reviewDecision"] == "maintainer"
    item, = report()["needsYou"]
    assert (item["reviewer"], item["verdict"], item["class"]) == ("Claude","approve","team")
    assert "Documentation agrees." in item["reason"]
    assert not report()["decidedWithoutYou"] and result(2)["verdict"]["verdict"] == "approve"

def case_3016():
    review_settings(delegate=False)
    config = json.loads((proj/".agents/orchestrator.json").read_text())
    config.update(delegate=True,maintainerPaths={repo:[] for repo in config["maintainerPaths"]})
    draft = drafted()
    draft["files"].update({".agents/guides/review-kickoff.md":"Forge!", ".agents/orchestrator.json":json.dumps(config)})
    scenario(draft, verdict())
    advance("Needs you")
    prompt = (task/"002.prompt").read_text()
    assert prompt.startswith("Review 12 in evadney-proj/specs/example") and "**/ev.json" in prompt
    assert "evadney-proj/.agents/tasks/i12-progress.md" in prompt and not report()["decidedWithoutYou"]
    configure(delegate=True)
    decision("answer", "Review the revised paths.")
    scenario(draft, verdict(), drafted(routine.replace(routine_path, "evadney-examples/sub/ev.json")), verdict())
    recorded(3)
    advance("Needs you")
    assert "Maintainer path: evadney-examples/sub/ev.json" in result(4)["reason"]
    assert not report()["decidedWithoutYou"]


def case_3018():
    own = "specs/bugs/029-own.md"
    other = "specs/bugs/030-other.md"
    def step(status, files):
        return dict(spec_step(status, files), milestone=own)
    core = routine + "\n## Proposed fix\nFix A.\n\n## Acceptance\nAccept A.\n\n## Language rules\nRule A.\n"
    headings = ["## Status", "## Integration notes", "## Found, not fixed", "### Checks run on the branch",
                "## Checks run on the branch", "### Found, not fixed"]
    body = core.replace("## Acceptance", "### Contract\nKeep.\n\n## Acceptance")
    steps = [step("awaiting approval", {own:body, other:"draft"})]
    for heading in headings:
        level = heading.split()[0]
        record = f"{heading}\nNew record.\n{level}# Detail\nNested text.\n"
        if level == "###":
            # Its same-level successor must still count toward the digest.
            body = body.replace("### Contract", record + "\n### Contract")
        else:
            body += "\n" + record
        steps.append(step("implementing added " + heading, {own:body}))
        body = body.replace(record, record.replace("New record.", "Edited record.").replace("Nested text.", "Edited nested text."))
        steps.append(step("implementing edited " + heading, {own:body}))
    steps[1]["files"][other] = "revised"
    steps[2]["files"].update({other:None, "specs/bugs/fixed/030-other.md":"revised"})
    last_record_update = len(steps)
    for original in ("Fix A.", "Accept A.", "Rule A.", "Keep."):
        body = body.replace(original, original + " Revised.")
        steps.append(step("handed off", {own:body}))
    body += "\n## Notes\nNew scope.\n"
    steps.append(step("handed off", {own:body}))
    steps.append(step("handed off", {own:body.replace("## Integration notes", "## Integration plan")}))
    scenario(*steps)
    advance("Needs you")
    listing = decision("approve").splitlines()
    assert listing[:-1] == [own]
    decision("approve", listing[-1])
    for n in range(2, len(steps)+1):
        recorded(n)
        if n <= last_record_update:
            assert result(n)["spec"]["digest"] == result(1)["spec"]["digest"]
            assert result(n)["next"] == "continue"
        else:
            advance("Needs you")
            assert result(n)["next"] == "Needs you" and "029-own.md" in result(n)["reason"]
            if n < len(steps):
                decision("approve", decision("approve").splitlines()[-1])

def case_3019():
    (root/"worktrees/a").mkdir(parents=True)
    for agent in ("a","gone"):
        (proj/f".agents/tasks/{agent}-progress.md").write_text("Status: awaiting approval\nUpdated: today\n")
    scenario(spec_step(), spec_step("blocked",{}), dict(code=3))
    advance("Needs you")
    port = start_panel()
    def wants(label):
        current = report()
        assert json.loads(wire(port,"GET","/api/status")[1]) == current
        hand, = current["agentsRunByHand"]
        assert (hand["agent"],hand["status"],hand["updated"]) == ("a","awaiting approval","today")
        assert all(item["agent"] not in ("a","gone") for group,items in current.items() if isinstance(items,list) and group!="agentsRunByHand" for item in items)
        assert current["needsYou"][0]["wants"] == label
        terminal = subprocess.check_output(cmd("status"),env=env,text=True)
        assert "AGENTS RUN BY HAND" in terminal and label in terminal
    wants("Approve the spec")
    decision("approve",decision("approve").splitlines()[-1])
    recorded(2)
    advance("Needs you")
    wants("Answer a question")
    decision("answer","Continue")
    scenario(dict(delay=30))
    until(lambda: (once(),(base/"agent-2.json").exists())[1])
    decision("stop")
    (session/"evadney-proj/.agents/tasks/i12-progress.md").write_text("Status: implementing\n")
    recorded(3)
    advance("Needs you")
    wants("Decide after a failure or Stop")

cases = {
    **{k[5:]:v for k,v in globals().items() if k.startswith(("case_23","case_24","case_30"))},
    "recovery": recovery,
    "lock_holder": lock_holder,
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
