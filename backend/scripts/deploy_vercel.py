"""Create, update and deploy the Vercel project for frontend/ (SPEC P6).

    python scripts/deploy_vercel.py setup --api-url https://recall-api.onrender.com
    python scripts/deploy_vercel.py deploy
    python scripts/deploy_vercel.py status
    python scripts/deploy_vercel.py ci

`ci` sets the GitHub Actions secrets VERCEL_TOKEN, VERCEL_ORG_ID and VERCEL_PROJECT_ID (piped to `gh`, never
printed) and switches off Vercel's own git deployments, so .github/workflows/vercel.yml is the only path.

Never run `vercel deploy` in the working folder: it uploads whatever is there, including deploy.env and
the service account key. `deploy` uploads a `git archive` of origin/main, so only committed files.
The token goes to Vercel through the environment, never on a command line.
"""

import argparse
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[2]
API = "https://api.vercel.com"
NAME = "recall"
REPO = "fsdev87/recall"
CLI = "vercel@latest"


class Vercel:
    def __init__(self) -> None:
        self._token = (dotenv_values(ROOT / "deploy.env").get("VERCEL_TOKEN") or "").strip()
        if not self._token:
            sys.exit("VERCEL_TOKEN is missing from deploy.env")
        self.team = self.call("GET", "/v2/user", team=False)["user"]["defaultTeamId"]

    def say(self, text: str) -> None:
        print(text.replace(self._token, "***"), flush=True)

    def call(self, method: str, path: str, body=None, team: bool = True, missing_ok: bool = False):
        if team:
            path += f"{'&' if '?' in path else '?'}teamId={self.team}"
        request = urllib.request.Request(
            f"{API}{path}",
            data=None if body is None else json.dumps(body).encode(),
            method=method,
            headers={
                "Authorization": f"Bearer {self._token}",
                "Content-Type": "application/json",
                "User-Agent": "deploy-script",
            },
        )
        for attempt in range(5):
            try:
                with urllib.request.urlopen(request, timeout=60) as response:
                    data = response.read()
                    return json.loads(data) if data else None
            except urllib.error.HTTPError as error:
                if error.code == 404 and missing_ok:
                    return None
                if attempt < 4 and (error.code == 429 or (error.code >= 500 and method == "GET")):
                    time.sleep(2 ** (attempt + 1))
                    continue
                self.say(f"{method} {path.split('?')[0]} failed: {error.code} {error.read().decode(errors='replace')[:600]}")
                sys.exit(1)

    def project(self) -> dict | None:
        project = self.call("GET", f"/v9/projects/{NAME}", missing_ok=True)
        # `ci` disconnects the git repository, so an unlinked project is ours too.
        if project and (link := project.get("link")):
            if f"{link.get('org')}/{link.get('repo')}" != REPO:
                sys.exit(f"a project named {NAME} exists for something else, not touching it")
        return project

    def setup(self, api_url: str) -> None:
        variable = {
            "key": "NEXT_PUBLIC_API_URL",
            "value": api_url.rstrip("/"),
            "type": "plain",
            "target": ["production", "preview"],
        }
        if project := self.project():
            self.call("POST", f"/v10/projects/{project['id']}/env?upsert=true", variable)
            self.say("updated NEXT_PUBLIC_API_URL")
        else:
            self.call(
                "POST",
                "/v11/projects",
                {
                    "name": NAME,
                    "framework": "nextjs",
                    "rootDirectory": "frontend",
                    "gitRepository": {"type": "github", "repo": REPO},
                    "environmentVariables": [variable],
                },
            )
            self.say(f"created {NAME}")

    def deploy(self) -> None:
        if not (project := self.project()):
            sys.exit("run setup first")
        if not (npx := shutil.which("npx")):
            sys.exit("npx is not installed")
        subprocess.run(["git", "-C", str(ROOT), "fetch", "-q", "origin", "main"], check=True)
        archive = subprocess.run(
            ["git", "-C", str(ROOT), "archive", "--format=zip", "origin/main"], check=True, capture_output=True
        ).stdout
        env = os.environ | {"VERCEL_TOKEN": self._token, "VERCEL_ORG_ID": self.team, "VERCEL_PROJECT_ID": project["id"]}
        with tempfile.TemporaryDirectory(prefix="recall-deploy-", ignore_cleanup_errors=True) as folder:
            zipfile.ZipFile(io.BytesIO(archive)).extractall(folder)
            done = subprocess.run(
                [npx, "--yes", CLI, "deploy", "--prod", "--yes"],
                cwd=folder, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=560,
            )
        for line in (done.stdout + done.stderr).splitlines()[-14:]:
            self.say(re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", line))
        if done.returncode:
            sys.exit(done.returncode)

    def ci(self) -> None:
        if not (project := self.project()):
            sys.exit("run setup first")
        if not (gh := shutil.which("gh")):
            sys.exit("the GitHub CLI (gh) is not installed")
        values = {"VERCEL_TOKEN": self._token, "VERCEL_ORG_ID": self.team, "VERCEL_PROJECT_ID": project["id"]}
        for name, value in values.items():
            done = subprocess.run([gh, "secret", "set", name, "--repo", REPO], input=value, text=True, capture_output=True)
            if done.returncode:
                sys.exit(f"gh secret set {name} failed: {self._mask(done.stderr)[:300]}")
            self.say(f"set repo secret {name}")
        # gitProviderOptions.createDeployments=disabled did not stop git deployments (checked 23 Nov 2026), so
        # the repository is disconnected: Vercel then deploys only what GitHub Actions or `deploy` uploads.
        if project.get("link"):
            self.call("DELETE", f"/v9/projects/{project['id']}/link")
        after = self.call("GET", f"/v9/projects/{project['id']}")
        self.say(f"vercel git connection: {'still linked' if after.get('link') else 'disconnected'}")

    def _mask(self, text: str) -> str:
        for value in (self._token, self.team):
            text = text.replace(value, "***")
        return text

    def status(self) -> None:
        if not (project := self.project()):
            sys.exit("the project does not exist yet")
        link = project.get("link") or {}
        git = f"{link.get('org')}/{link.get('repo')}" if link else "disconnected (deploys come from GitHub Actions)"
        self.say(f"root={project.get('rootDirectory')} git={git}")
        for domain in self.call("GET", f"/v9/projects/{project['id']}/domains")["domains"]:
            self.say(f"domain https://{domain['name']} verified={domain['verified']}")
        variables = self.call("GET", f"/v9/projects/{project['id']}/env")["envs"]
        self.say(f"env {[(v['key'], sorted(v['target'])) for v in variables]}")
        for deploy in self.call("GET", f"/v6/deployments?projectId={project['id']}&limit=5")["deployments"]:
            sha = ((deploy.get("meta") or {}).get("githubCommitSha") or "")[:7] or "(upload)"
            reason = deploy.get("errorMessage") or ""
            self.say(f"deploy {deploy.get('state')} source={deploy.get('source')} target={deploy.get('target')} {sha} {reason}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", choices=("setup", "deploy", "status", "ci"))
    parser.add_argument("--api-url")
    args = parser.parse_args()
    sys.stdout.reconfigure(errors="replace")  # the CLI prints symbols cp1252 cannot encode
    vercel = Vercel()
    if args.action == "setup":
        if not args.api_url:
            parser.error("setup needs --api-url")
        vercel.setup(args.api_url)
    elif args.action == "deploy":
        vercel.deploy()
    elif args.action == "ci":
        vercel.ci()
    vercel.status()


if __name__ == "__main__":
    main()
