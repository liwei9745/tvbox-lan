"""Rules-only Agent MVP: advice from evidence, never a verdict mutation."""
import sys, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "admin"))
import source_agent

class SourceAgentTests(unittest.TestCase):
    def test_unknown_never_called_dead(self):
        r = source_agent.diagnose({"status":"unknown","searchState":"unknown","searchError":"timeout"})
        self.assertTrue(r["ok"]); self.assertEqual(r["scope"], "advice_only"); self.assertFalse(r["autoApply"])
        self.assertIn("不判死", r["title"]); text = " ".join(r["actions"]); self.assertIn("不计入 failStreak", text)

    def test_search_bad_variants_have_specific_hypothesis(self):
        for state, needle in (("polluting","搜索污染"),("unsearchable","搜不到"),("list_only","搜索接口")):
            r = source_agent.diagnose({"status":"searchbad","searchState":state,"pollutionItems":2 if state=="polluting" else 0})
            self.assertIn(needle, r["title"] + " " + r["hypothesis"]); self.assertTrue(r["actions"])
            if state == "polluting": self.assertIn("降为 candidate", " ".join(r["actions"]))

    def test_ok_without_device_play_asks_for_local_play(self):
        r = source_agent.diagnose({"status":"ok","media_ok":True,"searchState":"ok","hasPlaybackCandidate":True,"playbackOk":False})
        self.assertIn("本机实播", r["title"]); self.assertIn("本机实播", " ".join(r["actions"]))
        r2 = source_agent.diagnose({"status":"ok","media_ok":True,"searchState":"ok","playbackOk":True})
        self.assertIn("实播证据", r2["title"])

    def test_client_with_candidate_returns_valid_advice_not_status(self):
        r = source_agent.diagnose({"status":"client","hasPlaybackCandidate":True})
        self.assertIn("本机实播", r["title"]); self.assertNotIn("verdict", r)

if __name__ == "__main__": unittest.main()