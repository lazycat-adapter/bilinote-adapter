"""Exercise both web stacks against one disposable volume before building the LPK."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import tarfile
import tempfile
import time
from urllib.error import URLError
from urllib.request import Request, urlopen

import yaml


ROOT = Path(__file__).resolve().parents[1]
PACKAGE = "cloud.lzaycat.app.bilinote"
URL = f"https://dl.lazycatmicroserver.com/appstore/lpks/pkgs/{PACKAGE}/{PACKAGE}-v2.0.0.lpk"
SHA = "add5cddd71cacabce7200088c11facfd18df0bdfdc08c60f1f505807d5f04d5a"
OLD = "bilinote-upgrade-baseline:2.0.0"


def docker(*args, **kwargs):
    return subprocess.check_output(["docker", *args], text=True, **kwargs).strip()


def baseline(lpk):
    with lpk.open("rb") as stream:
        digest = hashlib.sha256()
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    if digest.hexdigest() != SHA:
        raise ValueError("Store baseline checksum mismatch")
    with tarfile.open(lpk) as src:
        def member(name):
            return src.extractfile(name)
        manifest = yaml.safe_load(member("manifest.yml"))
        index = json.load(member("images/index.json"))
        def blob(item):
            return "images/blobs/" + item["digest"].replace(":", "/")
        image = json.load(member(blob(index["manifests"][0])))
        config = blob(image["config"])
        layers = [blob(layer) for layer in image["layers"]]
        # Docker's classic and containerd stores both understand Docker archives.
        mapping = [{"Config": config, "Layers": layers, "RepoTags": [OLD]}]
        with subprocess.Popen(["docker", "load"], stdin=subprocess.PIPE) as loader:
            with tarfile.open(mode="w|", fileobj=loader.stdin) as out:
                raw = json.dumps(mapping).encode()
                entry = tarfile.TarInfo("manifest.json")
                entry.size = len(raw)
                out.addfile(entry, io.BytesIO(raw))
                for name in [config, *layers]:
                    out.addfile(src.getmember(name), member(name))
            loader.stdin.close()
            if loader.wait():
                raise RuntimeError("Could not load baseline OCI layers")
    return manifest["services"]["bilinotev2"]


def http(base, path, data=None, raw=False):
    req = Request(base + path, data=None if data is None else json.dumps(data).encode(),
                  headers={"Content-Type": "application/json"})
    with urlopen(req, timeout=8) as response:
        body = response.read()
    if raw:
        return body
    result = json.loads(body)
    assert result["code"] == 0, result.get("msg")
    return result["data"]


def ready(container):
    port = docker("port", container, "80/tcp").splitlines()[0].split(":")[-1]
    base = f"http://127.0.0.1:{port}"
    for _ in range(120):
        try:
            http(base, "/api/sys_check")
            assert b'<div id="root">' in http(base, "/", raw=True)
            return base
        except (OSError, URLError):
            time.sleep(2)
    print(docker("logs", "--tail", "40", container))
    raise TimeoutError("BiliNote did not serve its frontend and backend")


def run_upgrade(lpk, source, profile):
    old = baseline(lpk)
    spec = yaml.safe_load((ROOT / "lzc-manifest.yml").read_text())
    new = spec["services"]["bilinotev2"]
    assert spec["application"]["subdomain"] == "bilinotev2"
    assert new["binds"] == old["binds"] == ["/lzcapp/var:/lzcapp/var"]
    assert new["environment"]["DATABASE_URL"] == old["environment"]["DATABASE_URL"]
    volume = docker("volume", "create")
    current = None

    def start(service, image, port=""):
        args = ["run", "-d", "--platform", "linux/amd64", "-p", f"127.0.0.1:{port}:80",
                "-v", volume + ":/lzcapp/var", "-v", str(ROOT / "content") + ":/lzcapp/pkg/content:ro"]
        for key, value in service["environment"].items():
            args.extend(["-e", f"{key}={value}"])
        if "entrypoint" in service:
            args.extend(["--entrypoint", service["entrypoint"]])
        return docker(*args, image, *shlex.split(service.get("command", "")))

    def browser(phase, base):
        chrome = shutil.which("google-chrome") or shutil.which("chromium")
        if not chrome:
            raise RuntimeError("Chrome is required for browser-history acceptance")
        subprocess.run(["node", str(ROOT/"scripts/test-history.cjs"), phase, base, str(profile), chrome], check=True)

    def verify(base):
        assert any(row["name"] == "migration-fixture" for row in http(base, "/api/get_all_providers"))
        assert http(base, "/api/get_downloader_cookie/bilibili")["cookie"] == "fixture-cookie"
        assert http(base, "/api/task_status/upgrade-fixture")["result"]["markdown"] == "旧版笔记"
        assert http(base, "/static/screenshots/fixture.txt", raw=True) == b"test-screenshot"
        assert http(base, "/uploads/fixture.txt", raw=True) == b"test-upload"

    try:
        current = start(old, OLD)
        base = ready(current)
        http(base, "/api/add_provider", {"name":"migration-fixture","api_key":"fixture",
             "type":"openai","base_url":"https://example.invalid/v1","logo":""})
        http(base, "/api/update_downloader_cookie", {"platform":"bilibili","cookie":"fixture-cookie"})
        docker("exec", current, "sh", "-ec", """
            cd /app/backend
            printf '%s' '{"markdown":"旧版笔记","audio_meta":{"title":"服务器旧笔记"}}' >note_results/upgrade-fixture.json
            printf test-screenshot >static/screenshots/fixture.txt
            printf test-upload >uploads/fixture.txt
            for d in data models uploads vector_db logs; do printf '%s' "$d" >"$d/.upgrade-fixture"; done
            cp config/transcriber.json /lzcapp/var/expected.json
            """)
        verify(base)
        browser("old", base)
        docker("stop", "-t", "15", current)
        docker("rm", current)
        current = start(new, source, base.rsplit(":", 1)[1])
        for attempt in range(2):
            if attempt:
                docker("restart", current)
            base = ready(current)
            verify(base)
            browser("new", base)
            conf = http(base, "/api/transcriber_config")
            assert (conf["transcriber_type"], conf["whisper_model_size"]) == ("fast-whisper","base")
            docker("exec", current, "sh", "-ec", """
                cd /app/backend
                cmp /lzcapp/var/expected.json config/transcriber.pre-faster-whisper.json
                for d in data models uploads vector_db logs; do test "$(cat "$d/.upgrade-fixture")" = "$d"; done
                python -c 'import sqlite3; db=sqlite3.connect("file:/lzcapp/var/bili_note.db?mode=ro", uri=True); assert db.execute("pragma integrity_check").fetchone()==("ok",)'
                """)
        print("PASS: store 2.0.0 → candidate → restart; API, SQLite, files and engine settings")
    finally:
        if current:
            subprocess.run(["docker", "rm", "-f", current], check=False)
        docker("volume", "rm", volume)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--baseline", type=Path)
    args = parser.parse_args()
    manifest = (ROOT / "lzc-manifest.yml").read_text()
    source = re.search(r"^\s*# upstream: (ghcr\.io/jefferyhcool/bilinote:[^\s@]+@sha256:[a-f0-9]{64})$", manifest, re.M)
    if not source:
        raise ValueError("Missing prepared BiliNote image digest")
    with tempfile.TemporaryDirectory() as temp:
        subprocess.run(["docker", "--config", temp, "pull", "--platform", "linux/amd64", source[1]], check=True)
        lpk = args.baseline or Path(temp)/"baseline.lpk"
        if not args.baseline:
            subprocess.run(["curl", "-fLsS", "--retry", "3", "--max-time", "600", "-o", str(lpk), URL], check=True)
        subprocess.run(["npm", "ci", "--prefix", str(ROOT/"scripts"), "--ignore-scripts", "--no-audit", "--no-fund"], check=True)
        run_upgrade(lpk, source[1], Path(temp)/"browser-profile")
