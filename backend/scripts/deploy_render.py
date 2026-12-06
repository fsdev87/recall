"""Create, update and watch the Render service (SPEC P6).

    python scripts/deploy_render.py status
    python scripts/deploy_render.py deploy [--frontend-origin https://recall.vercel.app] [--demo-user-id UUID]

`deploy` creates the service if needed, otherwise it updates only the settings listed below, then deploys
main. It loads backend/.env, deploy.env and the service account key to send them to Render's API and
nowhere else. Every loaded value is masked in what it prints.
"""

import argparse
import json
import uuid
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from dotenv import dotenv_values

BACKEND = Path(__file__).resolve().parents[1]
ROOT = BACKEND.parent

API = "https://api.render.com/v1"
# A4: moved from Singapore to Oregon on 6 Dec 2026, when Gemini started refusing Singapore calls ("User
# location is not supported"). The old service "recall-api" is suspended, not deleted.
NAME = "recall-api-us"
REGION = "oregon"
REPO = "https://github.com/fsdev87/recall"
SECRET_FILE = "service-account.json"
TERMINAL = {"live", "build_failed", "update_failed", "canceled", "pre_deploy_failed", "deactivated"}
# Already public in render.yaml or .env.example, so masking them would only garble the output.
# The evaluation's own key stays on the laptop (D74).
LOCAL_ONLY = {"GEMINI_EVAL_API_KEY"}
PUBLIC = {"FRONTEND_ORIGIN", "WHISPER_MODEL", "GEMINI_MODEL", "EMBEDDING_MODEL", "APP_TIMEZONE", "RUN_MIGRATIONS",
          "STORAGE_BACKEND"}
# A4 (D88, D89): settings only the deployed API has. They live in deploy.env, so local runs, tests and the
# evaluation keep accounts off. DEMO_EMAIL and DEMO_PASSWORD stay on the laptop.
RENDER_ONLY = ("AUTH_SECRET", "JOBS_SECRET", "STORAGE_BACKEND", "ALLOW_SIGNUP", "SUPABASE_URL", "SUPABASE_SERVICE_KEY",
               "SMTP_HOST", "SMTP_PORT", "SMTP_USER", "SMTP_PASSWORD", "MAIL_FROM", "PUBLIC_APP_URL")


class Render:
    def __init__(self) -> None:
        token = (dotenv_values(ROOT / "deploy.env").get("RENDER_API_KEY") or "").strip()
        if not token:
            sys.exit("RENDER_API_KEY is missing from deploy.env")
        self._token = token
        self.masked = {token}

    def say(self, text: str) -> None:
        for value in sorted(self.masked, key=len, reverse=True):
            if len(value) >= 6:
                text = text.replace(value, "***")
        print(text, flush=True)

    def call(self, method: str, path: str, body=None):
        request = urllib.request.Request(
            f"{API}{path}",
            data=None if body is None else json.dumps(body).encode(),
            method=method,
            headers={
                "Authorization": f"Bearer {self._token}",
                "Accept": "application/json",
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
                # Only retry what is safe to repeat: a POST that timed out may still have created something.
                if error.code == 429 or (error.code >= 500 and method != "POST"):
                    if attempt < 4:
                        time.sleep(2 ** (attempt + 1))
                        continue
                self.say(f"{method} {path} failed: {error.code} {error.read().decode(errors='replace')[:600]}")
                sys.exit(1)

    def find_service(self) -> dict | None:
        rows = [row["service"] for row in self.call("GET", f"/services?name={NAME}&limit=20")]
        ours = [s for s in rows if s["name"] == NAME]
        for service in ours:
            if (service.get("repo") or "").removesuffix(".git") != REPO:
                sys.exit(f"a service named {NAME} exists for another repository, not touching it")
        return ours[0] if ours else None


def environment(render: Render, frontend_origin: str | None, demo_user_id: str | None = None) -> tuple[list[dict], str]:
    values = {key: value or "" for key, value in dotenv_values(BACKEND / ".env").items() if key not in LOCAL_ONLY}
    key_file = ROOT / values["GOOGLE_SERVICE_ACCOUNT_JSON"]
    content = key_file.read_text(encoding="utf-8")
    render.masked |= {value for key, value in dotenv_values(BACKEND / ".env").items() if value and key not in PUBLIC}
    deploy_only = {k: v for k, v in dotenv_values(ROOT / "deploy.env").items() if k in RENDER_ONLY and v}
    render.masked |= {v for k, v in deploy_only.items() if k not in PUBLIC}
    values |= deploy_only
    values |= {"GOOGLE_SERVICE_ACCOUNT_JSON": f"/etc/secrets/{SECRET_FILE}", "RUN_MIGRATIONS": "false"}
    if frontend_origin:
        values["FRONTEND_ORIGIN"] = frontend_origin.rstrip("/")
    if demo_user_id:
        values["DEMO_USER_ID"] = str(uuid.UUID(demo_user_id))
    return [{"key": key, "value": value} for key, value in values.items()], content


def create(render: Render, env: list[dict], secret: str) -> tuple[dict, str | None]:
    owners = [row["owner"] for row in render.call("GET", "/owners?limit=20")]
    if len(owners) != 1:
        sys.exit("expected exactly one Render workspace")
    result = render.call(
        "POST",
        "/services",
        {
            "type": "web_service",
            "name": NAME,
            "ownerId": owners[0]["id"],
            "repo": REPO,
            "branch": "main",
            "rootDir": "backend",
            "autoDeployTrigger": "commit",
            "envVars": env,
            "secretFiles": [{"name": SECRET_FILE, "content": secret}],
            "serviceDetails": {
                "runtime": "docker",
                "plan": "free",
                "region": REGION,
                "healthCheckPath": "/health",
                "envSpecificDetails": {"dockerfilePath": "./Dockerfile", "dockerContext": "."},
            },
        },
    )
    return result["service"], result.get("deployId")


def update(render: Render, service: dict, env: list[dict], secret: str, keep: set[str]) -> str | None:
    base = f"/services/{service['id']}"
    # Without --frontend-origin or --demo-user-id, keep what Render has: backend/.env holds the localhost
    # origin and the development user, and the deployed API serves the presentation user (DEMO.md).
    live = {row["envVar"]["key"]: row["envVar"]["value"] for row in render.call("GET", f"{base}/env-vars?limit=100")}
    for item in env:
        if item["key"] in keep and live.get(item["key"]):
            item["value"] = live[item["key"]]
    for item in env:
        render.call("PUT", f"{base}/env-vars/{item['key']}", {"value": item["value"]})
    render.call("PUT", f"{base}/secret-files/{SECRET_FILE}", {"content": secret})
    started = render.call("POST", f"{base}/deploys", {"clearCache": "do_not_clear"})
    return (started or {}).get("id")


def wait_for_deploy(render: Render, service_id: str, deploy_id: str | None, limit_s: int) -> bool:
    deadline, last = time.monotonic() + limit_s, None
    while time.monotonic() < deadline:
        deploys = [row["deploy"] for row in render.call("GET", f"/services/{service_id}/deploys?limit=10")]
        deploy = next((d for d in deploys if not deploy_id or d["id"] == deploy_id), None)
        if deploy:
            if deploy["status"] != last:
                last = deploy["status"]
                render.say(f"deploy {(deploy.get('commit') or {}).get('id', '')[:7]}: {last}")
            if last in TERMINAL:
                return last == "live"
        time.sleep(10)
    render.say("still deploying: run `status` again")
    return False


def healthy(url: str) -> bool:
    for attempt in range(8):  # a free instance can take a minute to wake
        try:
            request = urllib.request.Request(f"{url}/health", headers={"User-Agent": "deploy-script"})
            with urllib.request.urlopen(request, timeout=70) as response:
                if json.load(response) == {"status": "ok"}:
                    return True
        except (OSError, ValueError):
            time.sleep(min(2 ** attempt, 20))
    return False


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", choices=("status", "deploy"))
    parser.add_argument("--frontend-origin")
    parser.add_argument("--demo-user-id", help="the user the deployed API serves (scripts/demo_seed.py prints it)")
    parser.add_argument("--timeout", type=int, default=540, help="seconds to wait for the deploy")
    args = parser.parse_args()

    render = Render()
    service, deploy_id = render.find_service(), None
    if args.action == "deploy":
        env, secret = environment(render, args.frontend_origin, args.demo_user_id)
        keep = {key for key, given in (("FRONTEND_ORIGIN", args.frontend_origin), ("DEMO_USER_ID", args.demo_user_id)) if not given}
        if service:
            deploy_id = update(render, service, env, secret, keep)
        else:
            service, deploy_id = create(render, env, secret)
            render.say(f"created {service['name']}")
    if not service:
        render.say("the service does not exist yet")
        return 1

    details = service.get("serviceDetails") or {}
    render.say(
        f"url={details.get('url')} plan={details.get('plan')} region={details.get('region')} "
        f"root={service.get('rootDir')} branch={service.get('branch')} "
        f"auto_deploy={service.get('autoDeployTrigger') or service.get('autoDeploy')}"
    )
    if details.get("plan") != "free":
        render.say("WARNING: the service is not on the free plan")
        return 1
    if not wait_for_deploy(render, service["id"], deploy_id, args.timeout):
        return 1
    ok = healthy(details["url"])
    render.say(f"health: {'ok' if ok else 'FAILED'}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
