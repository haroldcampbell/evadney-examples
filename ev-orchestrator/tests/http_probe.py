import hashlib
import http.client
import json
import os
from pathlib import Path
import select
import socket
import subprocess
import sys
import time

mode, directory = sys.argv[1:]
try:
    parent = subprocess.check_output(["/bin/ps", "-o", "comm=", "-p", str(os.getppid())], text=True).strip()
except (OSError, subprocess.CalledProcessError):
    # Some sandbox profiles cannot launch ps. Ask Darwin for the same parent's path.
    import ctypes
    buffer = ctypes.create_string_buffer(4096)
    ctypes.CDLL("/usr/lib/libproc.dylib").proc_pidpath(os.getppid(), buffer, len(buffer))
    parent = os.fsdecode(buffer.value)
if not Path(parent).is_absolute() or Path(parent).name != "ev" or not os.access(parent, os.X_OK):
    sys.exit(f"Cannot locate the parent ev executable (ps reported {parent!r})")
ev = parent
artifact = str(Path(directory) / "screen.evb")
root = Path(directory) / "root"
tasks = root / "evadney-proj/.agents/tasks"
tasks.mkdir(parents=True)
(root/"worktrees/a").mkdir(parents=True)
progress = tasks / "a-progress.md"
progress.write_text("Status: blocked\nMilestone: specs/example.md\nUpdated: now\n## Waiting on the maintainer\n- choose\n")
env = dict(os.environ, HOME=directory, TMPDIR=directory, EV_CAPABILITIES="network")
def command(*args):
    return subprocess.run([ev, "run", artifact, "--", *args], env=env, cwd=root, capture_output=True, timeout=3)
def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]
port = free_port()
server = subprocess.Popen([ev, "run", artifact, "--", "serve", "--root", str(root), "--port", str(port)], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
streams = []
def request(route="/", method="GET", host=None):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
    connection.request(method, route, headers={"Host": host or "127.0.0.1:" + str(port)})
    response = connection.getresponse()
    answer = response.status, dict(response.getheaders()), response.read()
    connection.close()
    return answer
class Stream:
    def __init__(self):
        self.socket = socket.create_connection(("127.0.0.1", port), timeout=2)
        self.socket.sendall(("GET /events HTTP/1.0\r\nHost: 127.0.0.1:%s\r\n\r\n" % port).encode())
        self.buffer = b""
        while b"\r\n\r\n" not in self.buffer:
            self.buffer += self.socket.recv(65536)
        head, self.buffer = self.buffer.split(b"\r\n\r\n", 1)
        assert b"200" in head and b"text/event-stream" in head
        streams.append(self.socket)
    def event(self, timeout=2):
        deadline = time.monotonic() + timeout
        while b"\n\n" not in self.buffer:
            remaining = deadline - time.monotonic()
            if remaining <= 0 or not select.select([self.socket], [], [], remaining)[0]:
                return None
            part = self.socket.recv(65536)
            assert part, "stream closed"
            self.buffer += part
        event, self.buffer = self.buffer.split(b"\n\n", 1)
        return event.decode()
def snapshot():
    return {str(item.relative_to(root)): (item.stat().st_mode, item.stat().st_mtime_ns,
            hashlib.sha256(item.read_bytes()).hexdigest() if item.is_file() else "")
            for item in root.rglob("*")}
try:
    deadline = time.monotonic() + 3
    while True:
        try:
            assert request()[0] == 200
            break
        except OSError:
            assert server.poll() is None
            assert time.monotonic() < deadline
            select.select([], [], [], .01)
    if mode == "20":
        for route, content in [("/", "text/html"), ("/app.js", "text/javascript"), ("/app.css", "text/css"), ("/api/status", "application/json")]:
            code, headers, body = request(route)
            assert code == 200 and headers["Content-Type"].startswith(content) and body
        assert Stream().event().startswith("event: status\n")
        assert request("/missing")[0] == 404
        for method in ["POST", "PUT", "DELETE", "HEAD", "OPTIONS"]:
            status, headers, _ = request("/", method)
            assert status == 405 and headers["Allow"] == "GET"
    elif mode == "21":
        for route in ["/", "/app.js", "/app.css", "/api/status", "/events", "/missing"]:
            for host in ["foreign.example", "127.0.0.1", "localhost:1"]:
                assert request(route, host=host)[0] == 403
        assert request(host="localhost:" + str(port))[0] == 200
    elif mode == "22":
        for route, method, host in [("/", "GET", None), ("/app.js", "GET", None), ("/app.css", "GET", None),
                                    ("/api/status", "GET", None), ("/missing", "GET", None),
                                    ("/", "POST", None), ("/", "GET", "foreign.example")]:
            code, headers, body = request(route, method, host)
            assert headers["Cache-Control"] == "no-store"
            assert not any(key.lower().startswith("access-control-allow") for key in headers)
            policy = headers["Content-Security-Policy"]
            for directive in ["default-src 'none'", "script-src 'self'", "style-src 'self'", "connect-src 'self'"]:
                assert directive in policy
            assert "unsafe-inline" not in policy and "frame-ancestors 'self' vscode-webview: vscode-file:" in policy
    elif mode == "23":
        cli = command("status", "--root", str(root), "--json")
        assert cli.returncode == 0
        assert request("/api/status")[2] == cli.stdout.rstrip(b"\n")
    elif mode == "24":
        first, second = Stream(), Stream()
        assert first.event().startswith("event: status")
        assert second.event().startswith("event: status")
        assert request("/api/status")[0] == 200
        assert first.event(1.15) is None
        assert second.event(.05) is None
        start = time.monotonic()
        progress.write_text(progress.read_text().replace("Updated: now", "Updated: changed time"))
        assert "changed time" in first.event()
        assert "changed time" in second.event()
        assert time.monotonic() - start < 2
        assert first.event(16).startswith(": keepalive")
    elif mode == "25":
        stream = Stream()
        assert stream.event().startswith("event: status")
        tasks.chmod(0)
        assert request("/api/status")[0] == 503
        assert stream.event().startswith("event: problem")
        tasks.chmod(0o755)
        assert stream.event().startswith("event: status")
        assert request("/api/status")[0] == 200
    elif mode == "27":
        for args in [("--port", "0"), ("--port", "65536"), ("--port", "abc"), ("--port",), ("--unknown",)]:
            assert command("serve", *args).returncode == 2
        used = command("serve", "--port", str(port))
        assert used.returncode == 1 and used.stderr
        assert used.stdout.startswith(b"Serving ")
    elif mode == "28":
        before = snapshot()
        stream = Stream()
        stream.event()
        request("/api/status")
        request("/app.js")
        start = time.monotonic()
        server.terminate()
        server.wait(timeout=2)
        assert time.monotonic() - start < 2 and server.returncode == 0
        assert snapshot() == before
    else:
        raise AssertionError(mode)
finally:
    tasks.chmod(0o755)
    for stream in streams:
        stream.close()
    if server.poll() is None:
        server.terminate()
        try:
            server.wait(timeout=2)
        except subprocess.TimeoutExpired:
            server.kill()
            server.wait()
    stdout, stderr = server.communicate()
    assert server.returncode == 0, (stdout, stderr)
print("ok")

