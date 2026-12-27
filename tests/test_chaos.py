import unittest
from unittest.mock import patch

import just_pick


class ChaosTests(unittest.TestCase):
    def setUp(self):
        self.client = just_pick.app.test_client()
        self.items = [
            {"Id": "movie", "Name": "Film", "Type": "Movie"},
            {"Id": "series", "Name": "Show", "Type": "Series"},
            {"Id": "episode", "Name": "Pilot", "Type": "Episode", "SeriesName": "Show", "ParentIndexNumber": 1, "IndexNumber": 2},
        ]

    def test_modes_and_episode_display(self):
        with patch.object(just_pick, "library", return_value=self.items):
            for mode, expected in (("movies", {"movie"}), ("shows", {"series"}), ("chaos", {"movie", "episode"})):
                self.client.post("/", data={"mode": mode, "action": "spin"})
                with self.client.session_transaction() as state:
                    self.assertEqual(set(filter(None, state["slots"])), expected)
                if mode == "chaos":
                    page = self.client.get("/").get_data(as_text=True)
                    self.assertIn("Show · S01E02 · Pilot", page)

    def test_previous_both_session_is_reset(self):
        with self.client.session_transaction() as state:
            state.update(mode="both", slots=["series", None, None], locked=[True, False, False])
        with patch.object(just_pick, "library", return_value=self.items):
            self.client.get("/")
        with self.client.session_transaction() as state:
            self.assertEqual(state["mode"], "chaos")
            self.assertEqual(state["slots"], [None] * 3)

    def test_shows_episode_toggle_clears_locks_and_switches_pool(self):
        with patch.object(just_pick, "library", return_value=self.items):
            self.client.post("/", data={"mode": "shows", "action": "spin"})
            self.client.post("/", data={"action": "toggle0"})
            self.client.post("/", data={"mode": "shows", "episodes_included": "on", "action": "spin"})
            with self.client.session_transaction() as state:
                self.assertEqual(set(filter(None, state["slots"])), {"episode"})
                self.assertFalse(any(state["locked"]))
            self.client.post("/", data={"mode": "shows", "action": "spin"})
            with self.client.session_transaction() as state:
                self.assertEqual(set(filter(None, state["slots"])), {"series"})


if __name__ == "__main__":
    unittest.main()
