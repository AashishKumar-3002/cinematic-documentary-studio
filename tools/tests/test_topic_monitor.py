"""Exercise monitor retry, deduplication and scheduling boundaries without network calls."""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import topic_monitor as monitor

RSS = b'<rss><channel><item><title>A reveal</title><link>https://example.org/story</link></item></channel></rss>'


class MonitorTests(unittest.TestCase):
    def setUp(self):
        cache = monitor.ROOT / ".cache" / "monitor-tests"
        cache.mkdir(parents=True, exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=cache)
        self.addCleanup(self.temp.cleanup)
        self.config = Path(self.temp.name) / "config.json"
        self.time = datetime(2026, 12, 11, tzinfo=timezone.utc)
        self.write_config(self.time + timedelta(days=1))

    def write_config(self, expiry):
        self.config.write_text(json.dumps({
            "expires_at": expiry.isoformat(),
            "sources": [{"name": "Example", "url": "https://example.org/feed"}]
        }), encoding="utf-8")

    def state(self):
        return json.loads((self.config.parent / "state.json").read_text())

    def test_repeat_run_keeps_one_lead(self):
        for _ in range(2):
            self.assertEqual(monitor.run(self.config, lambda _: RSS, lambda: self.time), 0)
        self.assertEqual(len(self.state()["items"]), 1)
        self.assertEqual(self.state()["new_items"], 0)
        self.assertEqual((self.config.parent / "inbox.md").read_text().count("## A reveal"), 1)

    def test_failure_preserves_leads_and_recovery_clears_error(self):
        monitor.run(self.config, lambda _: RSS, lambda: self.time)
        def fail(_):
            raise OSError("temporary outage")
        self.assertEqual(monitor.run(self.config, fail, lambda: self.time), 1)
        self.assertEqual(len(self.state()["items"]), 1)
        self.assertEqual(len(self.state()["errors"]), 1)
        monitor.run(self.config, lambda _: RSS, lambda: self.time)
        self.assertEqual(self.state()["errors"], [])

    def test_expiry_makes_no_network_request(self):
        self.write_config(self.time)
        def unexpected(_):
            self.fail("Expired watch contacted network")
        self.assertEqual(monitor.run(self.config, unexpected, lambda: self.time), 0)

    def test_atom_alternate_link_and_bad_document(self):
        atom = b'<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>Trailer</title><link rel="self" href="https://example.org/api"/><link href="https://example.org/trailer"/></entry></feed>'
        self.assertEqual(monitor.parse_feed(atom)[0]["url"], "https://example.org/trailer")
        with self.assertRaises(ValueError):
            monitor.parse_feed(b"<html/>")

    def test_old_entries_excluded(self):
        old = RSS.replace(b"</item>", b"<pubDate>Wed, 01 Jan 2020 00:00:00 GMT</pubDate></item>")
        monitor.run(self.config, lambda _: old, lambda: self.time)
        self.assertEqual(len(self.state()["items"]), 0)


if __name__ == "__main__":
    unittest.main()
