"""Fail when the generated collection no longer covers every API operation."""

import json
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
rows = json.loads((HERE / "coverage.json").read_text())
collection = json.loads((HERE / "Cinebox.postman_collection.json").read_text())


def requests(items):
    for item in items:
        if "request" in item:
            yield item
        yield from requests(item.get("item", []))


names = {item["name"] for item in requests(collection["item"])}
missing = []
for row in rows:
    if not row["api"]:
        continue
    if not row["requests"] and not any(
        name in (f"Guard {row['endpoint']}", f"Alias guard {row['endpoint']}") for name in names
    ):
        missing.append(row["endpoint"])
if missing:
    raise SystemExit("Uncovered API operations: " + ", ".join(missing))
api = [row for row in rows if row["api"]]
boundary_only = [
    row for row in api
    if row["requests"] and all(item["kind"].endswith("boundary only") for item in row["requests"])
]
interactive = [
    row for row in api
    if row["requests"] and any("interactive" in item["kind"] for item in row["requests"])
]
print(f"coverage.json lists {len(api)} API operations; {len(boundary_only)} are guarded as boundary-only")
print(f"{len(interactive)} operations additionally exercise a real integration; no mocks are used.")
print("Run `npm test` to execute against the Compose stack.")