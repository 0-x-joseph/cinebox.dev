"""Prepare fixtures/inventory using the user's .env and Compose services."""

import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = ROOT / "postman"


def inside(script, marker):
    result = subprocess.run(
        ["docker", "compose", "exec", "-T", "api", "python", "-"],
        input=(HERE / "tools" / script).read_text(), text=True,
        cwd=ROOT, capture_output=True, check=True,
    )
    for line in result.stdout.splitlines():
        if line.startswith(marker):
            return json.loads(line[len(marker):])
    raise RuntimeError(f"The API did not return {marker}; inspect Compose logs")


def main():
    routes = inside("inventory.py", "POSTMAN_ROUTES=")
    (HERE / "inventory.json").write_text(json.dumps(routes, indent=2) + "\n")
    fixtures = inside("seed.py", "POSTMAN_FIXTURES=")
    template = json.loads((HERE / "environments/Compose.example.postman_environment.json").read_text())
    current = {item["key"]: item for item in template["values"]}
    for key, value in fixtures.items():
        current[key] = {"key": key, "value": value, "enabled": True,
                        "type": "secret" if any(part in key for part in
                        ("password", "token", "confirmation_key", "session_cookie")) else "default"}
    template["values"] = list(current.values())
    template["name"] = "Cinebox — Compose local (private fixtures)"
    output = HERE / "environments/Compose.local.postman_environment.json"
    output.write_text(json.dumps(template, indent=2) + "\n")
    output.chmod(0o600)
    actors = [key for key in fixtures if key.endswith("_username")]
    print(f"Prepared {len(routes)} route templates and {len(actors)} marked accounts in the Compose database.")
    print(f"Private Desktop environment: {output.relative_to(ROOT)}")
    print("No .env values or server secrets exported. Generate the collection next.")


if __name__ == "__main__":
    main()
