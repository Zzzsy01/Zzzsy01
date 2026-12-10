"""Save cards from their official public endpoints; reject failed responses."""

import argparse
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
CARDS = {
    "activity-graph.svg": "https://github-readme-activity-graph.vercel.app/graph?" + urlencode({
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
    if any(message in text for message in ("api rate limit exceeded", "user not found", "error fetching", "something went wrong")):
        raise ValueError("The endpoint returned an error card")
    return data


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
    cards = {}
    for name, url in CARDS.items():
        with urlopen(Request(url, headers={"User-Agent": "profile-public-widgets"}), timeout=45) as response:
            cards[name] = validate_svg(response.read())
    # A failed download leaves both saved cards intact.
    for name, data in cards.items():
        (ROOT / "assets/widgets" / name).write_bytes(data)


if __name__ == "__main__":
    main()
