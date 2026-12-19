"""Read stable PiNT GitHub tags. No credentials, redirects or caller-supplied URLs."""

from http.client import HTTPException, HTTPSConnection
import json
import re


REPOSITORY = "ReeceRRG12/PiNT-Hardware"
_NUMBER = r"(?:0|[1-9][0-9]{0,5})"
_VERSION = re.compile(rf"{_NUMBER}\.{_NUMBER}(?:\.{_NUMBER})?")
_COMMIT = re.compile("[0-9a-f]{40}")


def version_key(version):
    if not isinstance(version, str) or not _VERSION.fullmatch(version):
        raise ValueError("Expected a numeric PiNT version such as 0.6 or 0.6.1.")
    parts = tuple(int(n) for n in version.split("."))
    return parts + (0,) * (3 - len(parts))


def _get(host, path, size):
    connection = HTTPSConnection(host, timeout=6)
    try:
        connection.request("GET", path, headers={"User-Agent": "PiNT-Hardware"})
        response = connection.getresponse()
        if response.status != 200:
            raise RuntimeError(f"GitHub returned HTTP {response.status}. Try again later.")
        data = response.read(size + 1)
        if len(data) > size:
            raise RuntimeError("GitHub response exceeded the size limit.")
        return data
    except (OSError, HTTPException) as exc:
        raise RuntimeError("GitHub unavailable. Check internet access and the Pi clock.") from exc
    finally:
        connection.close()


def latest():
    """Return the numerically highest stable version and its exact commit."""
    stable = {}
    # GitHub does not guarantee numeric version ordering. Never silently use
    # incomplete results if the project outgrows this pagination limit.
    for page in range(1, 6):
        path = f"/repos/{REPOSITORY}/tags?per_page=100&page={page}"
        try:
            tags = json.loads(_get("api.github.com", path, 256 * 1024))
        except (ValueError, RecursionError) as exc:
            raise RuntimeError("Invalid GitHub tag response.") from exc
        if not isinstance(tags, list) or len(tags) > 100:
            raise RuntimeError("Unexpected GitHub tag response.")
        for item in tags:
            if not isinstance(item, dict) or not isinstance(item.get("name"), str):
                raise RuntimeError("Unexpected GitHub tag metadata.")
            tag = item["name"]
            if not tag.startswith("v") or not _VERSION.fullmatch(tag[1:]):
                continue
            commit = item.get("commit")
            sha = commit.get("sha") if isinstance(commit, dict) else None
            if not isinstance(sha, str) or not _COMMIT.fullmatch(sha):
                raise RuntimeError("Invalid GitHub release commit.")
            if stable.setdefault(tag[1:], sha) != sha:
                raise RuntimeError("Tag changed during lookup. Try again.")
        if len(tags) < 100:
            break
    else:
        raise RuntimeError("Too many GitHub tags to determine the latest version.")
    if not stable:
        raise RuntimeError("No stable PiNT tags found.")
    newest = max(stable, key=version_key)
    return newest, stable[newest]


def check(current):
    installed = version_key(current)
    newest, _ = latest()
    return {"current": current, "latest": newest, "available": version_key(newest) > installed}


def archive(sha):
    if not isinstance(sha, str) or not _COMMIT.fullmatch(sha):
        raise ValueError("Expected a full GitHub commit ID.")
    return _get("codeload.github.com", f"/{REPOSITORY}/tar.gz/{sha}", 8 * 1024 * 1024)
