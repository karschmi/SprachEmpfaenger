import json
import urllib.error
import urllib.request

from se import version

RELEASES_PAGE = "https://github.com/karschmi/SprachEmpfaenger/releases/latest"


def _version_numbers(tag: str) -> tuple[int, ...]:
    numbers = []
    for piece in tag.strip().lstrip("vV").split("."):
        digits = "".join(c for c in piece if c.isdigit())
        if not digits:
            break
        numbers.append(int(digits))
    return tuple(numbers)


def latest_release() -> tuple[str, str]:
    request = urllib.request.Request(
        "https://api.github.com/repos/karschmi/SprachEmpfaenger/releases/latest",
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": f"SprachEmpfaenger/{version.CURRENT or 'dev'}",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            release = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return "", RELEASES_PAGE
        raise
    return (release.get("tag_name") or "").strip(), release.get("html_url") or RELEASES_PAGE


def is_newer(tag: str) -> bool:
    latest = _version_numbers(tag)
    return bool(latest) and latest > _version_numbers(version.CURRENT)
