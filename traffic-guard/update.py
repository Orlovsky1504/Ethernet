"""Is there a newer release on GitHub? Asked only when the user presses."""
import json
import re
import urllib.request

import core

REPOSITORY = "Orlovsky1504/Ethernet"
API = f"https://api.github.com/repos/{REPOSITORY}/releases/latest"


def parse(tag):
    """(1, 4, 0) for "v1.4.0", None for anything else."""
    match = re.fullmatch(r"v?(\d{1,4})\.(\d{1,4})\.(\d{1,4})", str(tag))
    return tuple(map(int, match.groups())) if match else None


def newer(current=core.VERSION, url=API):
    """(version, page address) of a newer release, or None."""
    request = urllib.request.Request(url, headers={
        "User-Agent": f"TrafficGuard/{core.VERSION}",
        "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(request, timeout=10) as reply:
        answer = json.load(reply)
    found = parse(answer.get("tag_name") if isinstance(answer, dict) else None)
    if not found:
        raise ValueError("GitHub не сообщил номер версии")
    if found <= parse(current):
        return None
    version = ".".join(map(str, found))
    # Built here from the number: nothing else from the answer gets opened.
    return version, f"https://github.com/{REPOSITORY}/releases/tag/v{version}"
