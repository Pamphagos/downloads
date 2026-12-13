import argparse
import json
import os
from urllib.error import HTTPError
from urllib.request import Request, urlopen


def api(path: str, *, method: str = "GET") -> dict | None:
    url = f"{os.environ.get('GITHUB_API_URL', 'https://api.github.com')}/repos/{os.environ['GITHUB_REPOSITORY']}/{path}"
    request = Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}",
            "X-GitHub-Api-Version": "2022-11-28",
        },
        method=method,
    )
    try:
        with urlopen(request, timeout=30) as response:
            body = response.read()
            return json.loads(body) if body else None
    except HTTPError as error:
        raise RuntimeError(f"GitHub API {method} {path} failed with HTTP {error.code}") from error


def pages_artifacts() -> list[dict]:
    result = []
    page = 1
    while True:
        response = api(f"actions/artifacts?per_page=100&page={page}")
        artifacts = response["artifacts"]
        for artifact in artifacts:
            if artifact["name"] != "github-pages":
                continue
            if not artifact.get("workflow_run"):
                raise RuntimeError(f"Pages artifact {artifact['id']} has no workflow run. Keeping all artifacts.")
            result.append(artifact)
        if len(artifacts) < 100:
            return result
        page += 1


def event_sha() -> str | None:
    event_name = os.environ.get("GITHUB_EVENT_NAME")
    if event_name not in ("deployment_status", "workflow_run"):
        return None
    with open(os.environ["GITHUB_EVENT_PATH"], encoding="utf-8") as source:
        event = json.load(source)
    if event_name == "deployment_status":
        is_pages = event["deployment"]["environment"] == "github-pages"
        is_success = event["deployment_status"]["state"] == "success"
        if not (is_pages and is_success):
            return None
        return event["deployment"]["sha"]
    if event["workflow_run"]["conclusion"] != "success":
        return None
    return event["workflow_run"]["head_sha"]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--delete", action="store_true", help="Delete superseded artifacts. Otherwise, only print the plan.")
    args = parser.parse_args()

    artifacts = pages_artifacts()
    if not artifacts:
        print("No Pages artifacts found")
        return

    runs = {artifact["workflow_run"]["id"] for artifact in artifacts}
    run_details = {run_id: api(f"actions/runs/{run_id}") for run_id in runs}
    successful = [
        artifact
        for artifact in artifacts
        if run_details[artifact["workflow_run"]["id"]]["conclusion"] == "success"
    ]
    deployed_sha = event_sha()
    if deployed_sha:
        successful.extend(
            artifact
            for artifact in artifacts
            if artifact["workflow_run"]["head_sha"] == deployed_sha
        )
    if not successful:
        raise RuntimeError("No successfully deployed Pages artifact found. Keeping all artifacts.")

    keep = max(successful, key=lambda artifact: (artifact["created_at"], artifact["id"]))
    print(f"Keeping Pages artifact {keep['id']} from run {keep['workflow_run']['id']}")
    removed = 0
    bytes_removed = 0
    for artifact in artifacts:
        if artifact["id"] == keep["id"]:
            continue
        run = run_details[artifact["workflow_run"]["id"]]
        if run["status"] != "completed" or artifact["created_at"] >= keep["created_at"]:
            print(f"Keeping artifact {artifact['id']} because its run is active or newer")
            continue
        print(f"{'Deleting' if args.delete else 'Would delete'} artifact {artifact['id']} ({artifact['size_in_bytes']} bytes)")
        if args.delete:
            api(f"actions/artifacts/{artifact['id']}", method="DELETE")
        removed += 1
        bytes_removed += artifact["size_in_bytes"]
    print(f"{'Deleted' if args.delete else 'Would delete'} {removed} artifacts, {bytes_removed} bytes")


if __name__ == "__main__":
    main()
