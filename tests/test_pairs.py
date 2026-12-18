"""Check the paired summary on a hand-made score table."""

from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import pairs  # noqa: E402

ROWS = """benchmark,task_id,model,draw,workflow,solved,seconds,estimated_usd
s,a,m,original,plain,1,60,1.5
s,a,m,original,settled,0,180,2.5
s,b,m,original,plain,1,120,0.5
s,b,m,original,settled,1,60,1.0
s,c,m,original,plain,0,60,1.0
s,c,m,original,settled,1,60,1.0
s,d,m,original,plain,0,60,1.0
s,d,m,original,settled,0,60,1.0
s,e,m,original,plain,1,60,9.0
s,a,m,repeat,plain,0,60,9.0
s,a,other,original,plain,0,60,9.0
"""


class PairsTest(unittest.TestCase):
    def test_counts_only_complete_pairs_of_one_model_and_draw(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "scores.csv"
            path.write_text(ROWS)
            result = pairs.summary(path, "m")["s"]
        self.assertEqual({key: result[key] for key in ("pairs", "both", "neither", "plain_only", "settled_only")},
                         {"pairs": 4, "both": 1, "neither": 1, "plain_only": ["a"], "settled_only": ["c"]})
        self.assertEqual(result["workflows"]["plain"], {"solved": 2, "mean_minutes": 1.2, "usd": 4.0})
        self.assertEqual(result["workflows"]["settled"], {"solved": 2, "mean_minutes": 1.5, "usd": 5.5})


if __name__ == "__main__":
    unittest.main()
