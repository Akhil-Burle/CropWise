import unittest

from apply_review import convert

ROW = {"relative_path": "data/raw/a.jpg", "label": "lemon__leaf__melanose", "proposed_label": "",
       "reviewer": "AB", "review_notes": "clearly not melanose", "decision": "keep_label"}
LABELS = {"lemon__leaf__melanose", "lemon__leaf__canker"}


class ConvertTests(unittest.TestCase):
    def test_only_relabel_and_exclude_change_data(self):
        rows = [{**ROW, "decision": d} for d in ("keep_label", "uncertain", "needs_expert")]
        self.assertEqual(convert(rows, set(), LABELS), ([], []))

    def test_relabel_and_exclude(self):
        rows = [{**ROW, "decision": "propose_relabel", "proposed_label": "lemon__leaf__canker"},
                {**ROW, "relative_path": "data/raw/b.jpg", "decision": "exclude_candidate"}]
        out, problems = convert(rows, set(), LABELS)
        self.assertEqual(problems, [])
        self.assertEqual([(r["action"], r["label"]) for r in out], [("relabel", "lemon__leaf__canker"), ("exclude", "")])

    def test_test_images_and_bad_labels_are_refused(self):
        rows = [{**ROW, "decision": "exclude_candidate"},
                {**ROW, "relative_path": "data/raw/c.jpg", "decision": "propose_relabel", "proposed_label": "nope"},
                {**ROW, "relative_path": "data/raw/d.jpg", "decision": "propose_relabel", "proposed_label": "lemon__leaf__melanose"}]
        out, problems = convert(rows, {"data/raw/a.jpg"}, LABELS)
        self.assertEqual(out, [])
        self.assertEqual(len(problems), 3)


if __name__ == "__main__":
    unittest.main()
