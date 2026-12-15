"""Set up the local auction stack from the FrontEnd checkout."""
import base64
import getpass
import json
import os
from pathlib import Path
import shutil
from http.client import HTTPConnection, HTTPException
import subprocess
import sys
import time
import threading
import webbrowser
from http.server import ThreadingHTTPServer
from serve import Dashboard
from urllib.request import urlopen

HERE = Path(__file__).resolve().parent
PROJECTS = {"auction-house": "main", "Bidder-Simulation": "main", "sudoku-solver": "master"}
REGISTRY = "harbor.mantarias.com"
KUBE = ("kubectl", "--context", "k3d-auction", "-n", "auction")


def run(*args, capture=False, **kwargs):
    result = subprocess.run(args, check=True, text=True, stdout=subprocess.PIPE if capture else None, **kwargs)
    if capture:
        return result.stdout.strip()


def check_tools():
    # WSL non-login shells may omit snap-installed Helm.
    os.environ["PATH"] += os.pathsep + "/snap/bin"
    missing = [tool for tool in ("git", "make", "docker", "k3d", "kubectl", "helm") if not shutil.which(tool)]
    if missing:
        sys.exit("Missing tools: " + ", ".join(missing))
    run("docker", "info", capture=True)


def dashboard_running():
    client = HTTPConnection("127.0.0.1", 7778, timeout=3)
    try:
        client.request("GET", "/")
        response = client.getresponse()
        page = (HERE / "index.html").read_bytes()
        if response.status == 200 and response.read(len(page) + 1) == page:
            return True
    except ConnectionRefusedError:
        return False
    except (HTTPException, OSError):
        pass
    finally:
        client.close()
    sys.exit("Another application is using port 7778. Free the port and try again.")


def sync(name, branch):
    folder = HERE.parent / name
    repo = "cs-26-sw-7-04/" + name
    url = "https://github.com/" + repo
    print(f"Syncing {folder}", flush=True)
    if not folder.exists():
        run("git", "clone", "--branch", branch, url + ".git", folder)
        return
    if not (folder / ".git").exists():
        sys.exit(f"{folder} already exists and is not a Git checkout.")
    git = ("git", "-C", folder)
    origin = run(*git, "config", "--get", "remote.origin.url", capture=True)
    if origin.removesuffix(".git") not in (url, "git@github.com:" + repo, "ssh://git@github.com/" + repo):
        sys.exit(f"Unexpected origin in {folder}. Expected {url}.")
    if run(*git, "branch", "--show-current", capture=True) != branch:
        sys.exit(f"Switch {folder} to {branch} before running setup.")
    if run(*git, "status", "--porcelain", "--untracked-files=no", capture=True):
        sys.exit(f"Commit or stash tracked changes in {folder} before running setup.")
    run(*git, "pull", "--ff-only", "origin", branch)


def saved_harbor_auth():
    """Return only the Harbor entry usable by a Kubernetes image pull secret."""
    directory = Path(os.environ.get("DOCKER_CONFIG") or Path.home() / ".docker")
    try:
        config = json.loads((directory / "config.json").read_text())
        helper = config.get("credHelpers", {}).get(REGISTRY) or config.get("credsStore")
        if helper:
            result = run("docker-credential-" + helper, "get", input=REGISTRY,
                         capture=True, stderr=subprocess.DEVNULL, timeout=15)
            entry = json.loads(result)
            user, password = entry.get("Username"), entry.get("Secret")
            if user and user != "<token>" and password:
                return base64.b64encode(f"{user}:{password}".encode()).decode()
        else:
            auth = config.get("auths", {}).get(REGISTRY, {}).get("auth")
            if auth:
                user, _, password = base64.b64decode(auth, validate=True).partition(b":")
                if user and password:
                    return auth
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return None


def harbor_login():
    existing = run(*KUBE, "get", "secret", "harbor-pull", "--ignore-not-found", "-o", "name", capture=True)
    if not existing:
        print("Creating auction/harbor-pull from the Harbor login. Use a pull-only account.", flush=True)
    run("docker", "login", REGISTRY)
    if existing:
        print("Keeping the existing auction/harbor-pull secret.", flush=True)
        return None

    auth = saved_harbor_auth()
    if not auth:
        print("Docker did not store reusable credentials. Enter a pull-only account for Kubernetes.")
        user = input("Harbor username: ").strip()
        password = getpass.getpass("Harbor password or token: ")
        if not user or not password:
            sys.exit("Harbor credentials required.")
        auth = base64.b64encode(f"{user}:{password}".encode()).decode()
    return json.dumps({"auths": {REGISTRY: {"auth": auth}}})


def main():
    check_tools()
    dashboard_running()  # Check for port conflicts before deployment.
    for name, branch in PROJECTS.items():
        sync(name, branch)
    house = HERE.parent / "auction-house"
    bidders = HERE.parent / "Bidder-Simulation"
    run("make", "-C", house, "cluster-create")
    if run("kubectl", "config", "current-context", capture=True) != "k3d-auction":
        sys.exit("Expected the k3d-auction context. Deployment stopped.")
    config = harbor_login()
    run("make", "-C", house, "deploy-up")
    if config:
        secret = {
            "apiVersion": "v1", "kind": "Secret",
            "metadata": {"name": "harbor-pull", "namespace": "auction"},
            "type": "kubernetes.io/dockerconfigjson",
            "stringData": {".dockerconfigjson": config},
        }
        run(*KUBE, "create", "-f", "-", input=json.dumps(secret))
    # up depends on build. One invocation builds and imports the image once.
    run("make", "-C", bidders, "-j1", "build", "up")
    run(*KUBE, "rollout", "status", "deployment", "-l", "app=bidder", "--timeout=180s")
    for _ in range(30):
        try:
            with urlopen("http://127.0.0.1:7777/health", timeout=2) as response:
                if response.status == 200:
                    break
        except OSError:
            pass
        time.sleep(1)
    else:
        sys.exit("Auction house did not become healthy on port 7777. Check make -C ../auction-house deploy-status.")
    start_dashboard()


URL = "http://localhost:7778/"


def open_browser():
    # Windows interop opens the URL from the current WSL session.
    try:
        if os.environ.get("WSL_DISTRO_NAME") or os.environ.get("WSL_INTEROP"):
            if shutil.which("powershell.exe"):
                run("powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
                    f"Start-Process -FilePath '{URL}' -ErrorAction Stop", timeout=15)
                return
            if shutil.which("wslview"):
                run("wslview", URL, timeout=15)
                return
        if os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"):
            if shutil.which("xdg-open"):
                run("xdg-open", URL)
                return
            if webbrowser.open(URL):
                return
    except (OSError, subprocess.SubprocessError, webbrowser.Error):
        pass
    print(f"Automatic browser launch unavailable. Open {URL}", flush=True)


def start_dashboard():
    if dashboard_running():
        print(f"Dashboard already running at {URL}", flush=True)
        open_browser()
        return
    with ThreadingHTTPServer(("127.0.0.1", 7778), Dashboard) as server:
        print(f"Dashboard at {URL}  (Ctrl+C stops the dashboard only)", flush=True)
        # The socket is listening. Keep serving even if the desktop opener blocks.
        threading.Thread(target=open_browser, daemon=True).start()
        server.serve_forever()



if __name__ == "__main__":
    try:
        if sys.argv[1:] == ["--serve-only"]:
            start_dashboard()
        else:
            main()
    except subprocess.CalledProcessError as error:
        sys.exit(f"Setup stopped: {error}")
    except KeyboardInterrupt:
        sys.exit(130)
