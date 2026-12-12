import io
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from scripts import update_remote_cards as cards


def svg(text):
    return f'<svg xmlns="http://www.w3.org/2000/svg"><text>{text}</text></svg>'.encode()


class RefreshTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        self.graph = self.directory / "activity-graph.svg"
        self.quote = self.directory / "daily-quote.svg"
        for path in (self.graph, self.quote):
            path.write_bytes(svg("saved"))

    def run_refresh(self, responses):
        output = io.StringIO()
        with patch.object(cards, "urlopen", side_effect=responses), patch.object(cards.time, "sleep"), redirect_stdout(output):
            cards.refresh(self.directory)
        return output.getvalue()

    def test_402_keeps_graph_and_updates_quote_without_retrying_graph(self):
        log = self.run_refresh([HTTPError("https://example.org", 402, "Payment Required", {}, None),
                                io.BytesIO(svg("new quote"))])
        self.assertIn("::warning::Keeping saved activity-graph.svg", log)
        self.assertIn("402", log)
        self.assertEqual(self.graph.read_bytes(), svg("saved"))
        self.assertEqual(self.quote.read_bytes(), svg("new quote"))

    def test_retries_are_bounded_and_independent(self):
        log = self.run_refresh([TimeoutError(), io.BytesIO(svg("new graph")), *[TimeoutError()] * 3])
        self.assertIn("::warning::Keeping saved daily-quote.svg", log)
        self.assertEqual(self.graph.read_bytes(), svg("new graph"))
        self.assertEqual(self.quote.read_bytes(), svg("saved"))

    def test_invalid_responses_preserve_both_snapshots(self):
        log = self.run_refresh([io.BytesIO(b"<svg"), io.BytesIO(svg("API rate limit exceeded"))])
        self.assertEqual(log.count("::warning::"), 2)
        for path in (self.graph, self.quote):
            self.assertEqual(path.read_bytes(), svg("saved"))

    def test_bad_snapshot_cannot_hide_failure(self):
        self.graph.write_bytes(b"<html>Failed</html>")
        with self.assertRaises(ValueError):
            self.run_refresh([io.BytesIO(svg("User not found"))])
