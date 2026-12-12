"""Save cards from their official public endpoints; reject failed responses."""

import argparse
from http.client import HTTPException
from pathlib import Path
import time
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
CARDS = {
    "activity-graph.svg": "https://github-readme-activity-graph.ashutosh-dwivedi0710.workers.dev/graph?" + urlencode({
        "username": "Zzzsy01", "theme": "tokyo-night", "bg_color": "1a1b27",
        "color": "c0caf5", "title_color": "bb9af7", "line": "bb9af7", "point": "ff9e64",
        "area": "true", "hide_border": "true", "height": 280, "days": 31, "radius": 16}),
    "daily-quote.svg": "https://quotes-github-readme.vercel.app/api?" + urlencode({
        "type": "horizontal", "theme": "tokyonight"}),
}


def validate_svg(data):
    root = ET.fromstring(data)
    text = " ".join(root.itertext()).casefold()
    if root.tag != "{http://www.w3.org/2000/svg}svg" or not list(root):
        raise ValueError("The endpoint did not return a rendered SVG")
    if any(message in text for message in ("rate limit exceeded", "user not found", "error fetching",
                                            "something went wrong", "payment required", "deployment disabled")):
        raise ValueError("The endpoint returned an error card")
    return data


def download(url):
    request = Request(url, headers={"User-Agent": "profile-public-widgets"})
    for delay in (1, 3, None):
        try:
            with urlopen(request, timeout=20) as response:
                return validate_svg(response.read())
        except (OSError, HTTPException) as error:
            if isinstance(error, HTTPError):
                error.close()
                if error.code not in (408, 429, 500, 502, 503, 504):
                    raise
            if delay is None:
                raise
            time.sleep(delay)


def refresh(directory):
    for name, url in CARDS.items():
        path = directory / name
        try:
            data = download(url)
        except (OSError, HTTPException, ET.ParseError, ValueError) as error:
            # Missing or corrupt snapshots must still fail the workflow.
            validate_svg(path.read_bytes())
            print(f"::warning::Keeping saved {name} ({error})")
            continue
        path.write_bytes(data)
        print(f"Refreshed {name}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    if args.check:
        assert validate_svg(b'<svg xmlns="http://www.w3.org/2000/svg"><text>Contributions</text></svg>')
        for invalid in (b"<html>Failed</html>", b'<svg xmlns="http://www.w3.org/2000/svg"><text>User not found</text></svg>'):
            try:
                validate_svg(invalid)
            except ValueError:
                continue
            raise AssertionError("A failed response was accepted")
        print("SVG response validation passed.")
        return
    refresh(ROOT / "assets/widgets")


if __name__ == "__main__":
    main()
