"""Run the Nginx lab locally without editing /etc or stopping existing services."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from pathlib import Path
import base64
from http.client import HTTPConnection, HTTPException
import os
import secrets
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import time

LAB = Path(__file__).resolve().parent
ROOT = LAB.parent
HOST = "127.0.0.1"
API = "/api/projects"
SITE = "depresshub.local"


def check(ok, label):
    if not ok:
        raise RuntimeError(label)
    print("PASS", label, flush=True)


def ports():
    with ExitStack() as stack:
        sockets = [stack.enter_context(socket.socket()) for _ in range(4)]
        for sock in sockets:
            sock.bind((HOST, 0))
        return [s.getsockname()[1] for s in sockets]


def setup(folder, http, https, first, second):
    # These pages reproduce the responses saved in check_output.txt.
    pages = {
        "depresshub/docs/index.html": "Документация DepressHub",
        "depresshub/admin/index.html": "DepressHub Admin",
        "depresshub/errors/404.html": "Эта страница, как и ваш стартап, больше не существует.",
        "hope/index.html": "HopeHub",
    }
    for name, text in pages.items():
        page = folder / name
        page.parent.mkdir(parents=True, exist_ok=True)
        page.write_text(f'<meta charset="utf-8"><h1>{text}</h1>', encoding="utf-8")
    shutil.copy(ROOT / "static/index.html", folder / "depresshub/index.html")
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
                    "-days", "1", "-subj", "/CN=" + SITE, "-addext",
                    "subjectAltName=DNS:depresshub.local,DNS:hope.local",
                    "-keyout", "depresshub.key", "-out", "depresshub.crt"],
                   cwd=folder, check=True, stderr=subprocess.PIPE)
    password = secrets.token_hex(16)
    hashed = subprocess.check_output(["openssl", "passwd", "-apr1", "-stdin"],
                                     input=password + "\n", text=True)
    (folder / ".htpasswd").write_text("admin:" + hashed)
    site = (LAB / "nginx.conf").read_text()
    for old, new in [
        ("/etc/nginx/ssl/", "./"), ("/etc/nginx/.htpasswd", "./.htpasswd"),
        ("/var/www/", "./"), ("127.0.0.1:5001", f"{HOST}:{first}"),
        ("127.0.0.1:5002", f"{HOST}:{second}"),
        ("listen 80", f"listen {HOST}:{http}"),
        ("listen 443", f"listen {HOST}:{https}"),
        ("https://$host$request_uri", f"https://$host:{https}$request_uri"),
    ]:
        site = site.replace(old, new)
    temp = "\n".join(f"{kind}_temp_path {kind};" for kind in
                     ("client_body", "proxy", "fastcgi", "uwsgi", "scgi"))
    (folder / "nginx.conf").write_text(
        "pid nginx.pid; error_log stderr error; events {}\nhttp {\n"
        "access_log off; default_type text/html;\n" + temp + "\n" + site + "\n}\n")
    return password


def stop(process):
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


def start(stack, folder, args, port, **env):
    log = stack.enter_context((folder / f"{port}.log").open("w+"))
    proc = subprocess.Popen(args, cwd=ROOT, env={**os.environ, **env},
                            stdout=log, stderr=log)
    stack.callback(stop, proc)
    for _ in range(100):
        if proc.poll() is not None:
            log.seek(0)
            raise RuntimeError(log.read())
        try:
            with socket.create_connection((HOST, port), timeout=0.2):
                return proc
        except OSError:
            time.sleep(0.1)
    raise RuntimeError(f"Не дождался запуска на порту {port}")


def run(folder, stack):
    http, https, first, second = ports()
    password = setup(folder, http, https, first, second)
    tls = ssl.create_default_context(cafile=str(folder / "depresshub.crt"))
    nginx = shutil.which("nginx") or "/usr/sbin/nginx"
    cmd = [nginx, "-p", str(folder) + "/", "-c", "nginx.conf", "-e", "stderr"]
    subprocess.run(cmd + ["-t"], check=True)

    def backend(port, name):
        code = ("from app import app, init_db; init_db(); "
                f"app.run(host='127.0.0.1', port={port}, use_reloader=False)")
        return start(stack, folder, [sys.executable, "-c", code], port, INSTANCE_ID=name)

    backend(first, "backend-1")
    other = backend(second, "backend-2")
    start(stack, folder, cmd + ["-g", "daemon off;"], https)

    def get(path, host=SITE, auth=False, plain=False):
        headers = {"Host": host}
        if auth:
            token = base64.b64encode(("admin:" + password).encode()).decode()
            headers["Authorization"] = "Basic " + token
        conn = HTTPConnection(HOST, http if plain else https, timeout=5)
        try:
            conn.connect()
            if not plain:
                conn.sock = tls.wrap_socket(conn.sock, server_hostname=host)
            conn.request("GET", path, headers=headers)
            response = conn.getresponse()
            return response.status, response.headers, response.read().decode()
        finally:
            conn.close()

    code, headers, _ = get("/", plain=True)
    check(code == 301 and headers["Location"] == f"https://{SITE}:{https}/", "301 HTTPS")
    for path, host, status, marker in [
        ("/", SITE, 200, "DepressHub"), ("/", "hope.local", 200, "HopeHub"),
        ("/docs/", SITE, 200, "Документация"), ("/admin/", SITE, 401, ""),
        ("/missing", SITE, 404, "стартап"),
    ]:
        code, _, body = get(path, host)
        check(code == status and marker in body, f"{host}{path} HTTP {status}")
    code, _, body = get("/admin/", auth=True)
    check(code == 200 and "DepressHub Admin" in body, "Basic Auth HTTP 200")

    def sample(count):
        ids = []
        for _ in range(count):
            code, headers, _ = get(API)
            if code != 200:
                raise RuntimeError(f"{API} HTTP {code}")
            ids.append(headers["X-Backend"] or "?")
            time.sleep(0.3)
        print("HTTP 200:", *ids, flush=True)
        return ids

    ids = sample(6)
    check(set(ids) == {"backend-1", "backend-2"} and
          all(a != b for a, b in zip(ids, ids[1:])), "Балансировка")
    stop(other)
    check(sample(5) == ["backend-1"] * 5, "Отказ backend-2")
    backend(second, "backend-2")
    time.sleep(11)  # fail_timeout=10s in nginx.conf
    check(set(sample(4)) == {"backend-1", "backend-2"}, "Восстановление")
    time.sleep(2)
    with ThreadPoolExecutor(max_workers=12) as pool:
        codes = list(pool.map(lambda _: get(API)[0], range(24)))
    check(set(codes) == {200, 429}, f"Лимит запросов: {codes.count(429)}/24 HTTP 429")


if __name__ == "__main__":
    try:
        with tempfile.TemporaryDirectory(prefix="depresshub-") as tmp, ExitStack() as stack:
            run(Path(tmp), stack)
    except (RuntimeError, OSError, subprocess.CalledProcessError, HTTPException) as exc:
        sys.exit(f"FAIL {exc}")
