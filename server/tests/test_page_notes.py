"""A notebook's page notes, edited in Obsidian and on the reMarkable (STANDARDS.md has no part in this: the rules
are the plugin's "Changed in both places" setting)."""
import unittest

from fake_remarkable import LOG, fresh, set_mode, svc

PATH = "Work/Log"


class PageNotes(unittest.TestCase):
    def setUp(self):
        self.remarkable, self.state = fresh()
        self.doc_id, self.page = self.remarkable.add_notebook(PATH, "# Log\nfirst line\nsecond line\nthird line\nfourth line")
        self.step()
        self.pages = svc.VAULT / "reMarkable/Work/Log/Log Pages"
        self.note = self.pages / "Page 01.md"

    # ---- helpers
    def nb(self):
        return {"id": self.doc_id, "name": "Log", "folder": "Work", "stamp": str(self.remarkable.docs[PATH]["version"])}

    def step(self, times=1):
        for _ in range(times):
            known = self.state["notebooks"].get(self.doc_id, {})
            waiting = svc.check_writeback(self.nb(), known) if known.get("pages") else None
            if waiting != "waiting" and known.get("stamp") != self.nb()["stamp"]:
                svc.import_notebook(self.nb(), self.state, ["Work"])
            svc.settle_conflicts(self.state)

    def info(self):
        return self.state["notebooks"][self.doc_id]["pages"][self.page]

    def md(self):
        return self.note.read_text(encoding="utf-8")

    def obsidian(self, old, new):
        self.assertIn(old, self.md())
        self.note.write_text(self.md().replace(old, new), encoding="utf-8")

    def on_remarkable(self, old, new):
        self.remarkable.types(PATH, lambda t: t.replace(old, new))

    def copies(self):
        return sorted(self.pages.glob("* (copy*).md"))

    def conflicts(self):
        return self.state.get("conflicts", [])

    # ---- the cases
    def test_imported(self):
        self.assertIn("first line", self.md())

    def test_join_keeps_edits_in_different_places(self):
        set_mode("join")
        self.obsidian("first line", "first line, from Obsidian")
        self.on_remarkable("fourth line", "fourth line, from the reMarkable")
        self.step(4)
        for text in (self.md(), self.remarkable.text(PATH)):
            self.assertIn("from Obsidian", text)
            self.assertIn("from the reMarkable", text)
        self.assertFalse(self.copies())
        self.assertFalse(self.conflicts())
        seen = len(LOG)
        self.step(3)
        self.assertFalse([l for l in LOG[seen:] if "sent to the reMarkable" in l], "nothing more is sent once in step")

    def test_join_asks_about_the_same_line_once(self):
        set_mode("join")
        self.obsidian("second line", "second line A")
        self.on_remarkable("second line", "second line B")
        self.step(8)
        self.assertEqual(len(self.conflicts()), 1)
        self.assertEqual(len(self.copies()), 1, "one copy, however many passes follow")
        self.assertIn("second line B", self.md())
        self.assertIn("second line A", self.copies()[0].read_text(encoding="utf-8"))
        # the plugin's "keep this vault's": the copy goes into the note and is removed
        self.note.write_text(self.copies()[0].read_text(encoding="utf-8"), encoding="utf-8")
        self.copies()[0].unlink()
        self.step(4)
        self.assertIn("second line A", self.remarkable.text(PATH))
        self.assertNotIn("second line B", self.remarkable.text(PATH))
        self.assertFalse(self.conflicts())

    def test_ask_asks_about_different_places_too(self):
        self.obsidian("third line", "third line, Obsidian")
        self.on_remarkable("# Log", "# Log, reMarkable")
        self.step(6)
        self.assertEqual(len(self.conflicts()), 1)
        self.assertEqual(len(self.copies()), 1)
        self.assertIn("# Log, reMarkable", self.md())
        self.assertNotIn("third line, Obsidian", self.md())
        self.assertNotIn("third line, Obsidian", self.remarkable.text(PATH))
        self.copies()[0].unlink()            # the plugin's "keep the reMarkable's"
        self.step(4)
        self.assertFalse(self.conflicts())
        self.assertEqual(svc.note_text(self.note), self.remarkable.text(PATH))

    def test_an_edit_made_after_ours_arrived_is_no_conflict(self):
        self.obsidian("third line", "third line, sent")
        self.step(4)
        self.assertIsInstance(self.info().get("clock_from"), int)
        self.assertGreater(self.info()["clock_to"], self.info()["clock_from"])
        self.on_remarkable("fourth line", "fourth line, later")
        self.step(4)
        self.assertFalse(self.copies())
        self.assertFalse(self.conflicts())
        self.assertIn("fourth line, later", self.md())
        self.assertIsNone(self.info().get("clock_from"))

    def test_a_page_the_remarkable_merged_by_itself_is_taken_apart_and_held(self):
        self.obsidian("first line", "first line, Obsidian")
        self.step(4)
        # The reMarkable typed without having seen ours: its counters are then no higher than ours. Imitated here by
        # raising ours after the fact.
        self.info()["clock_to"] += 100000
        self.on_remarkable("second line", "second line\nwritten offline")
        self.step(4)
        self.assertEqual(len(self.conflicts()), 1)
        self.assertTrue(self.info().get("hold"))
        copy = self.copies()[0]
        self.assertIn("written offline", self.md())
        self.assertNotIn("first line, Obsidian", self.md())
        self.assertIn("first line, Obsidian", copy.read_text(encoding="utf-8"))
        self.assertNotIn("written offline", copy.read_text(encoding="utf-8"))
        # nothing moves while the choice is open
        self.note.write_text(self.md() + "typed while waiting\n", encoding="utf-8")
        self.on_remarkable("written offline", "written offline!")
        self.step(3)
        self.assertNotIn("typed while waiting", self.remarkable.text(PATH))
        self.assertEqual(len(self.copies()), 1)
        # the choice: this vault's version
        self.note.write_text(copy.read_text(encoding="utf-8"), encoding="utf-8")
        copy.unlink()
        self.step(4)
        self.assertIn("first line, Obsidian", self.remarkable.text(PATH))
        self.assertNotIn("written offline", self.remarkable.text(PATH))
        self.assertFalse(self.conflicts())
        self.assertFalse(self.info().get("hold"))
        self.assertEqual(svc.note_text(self.note), self.remarkable.text(PATH))

    def test_bold_follows_new_words(self):
        self.obsidian("# Log", "# Log **bold**")
        self.step(6)
        self.assertIn("**bold**", self.remarkable.text(PATH))
        self.assertFalse(self.copies())


if __name__ == "__main__":
    unittest.main()
