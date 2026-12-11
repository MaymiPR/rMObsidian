"""A note sent to the reMarkable, switched to a notebook, and edited on both sides."""
import unittest

from fake_remarkable import fresh, svc

REL = "Notes/Trip.md"
DOC = "Obsidian/Notes/Trip"
TEXT = "# Plan\nA line with **bold** and *italic* words.\nA plain line.\n\n- item one\n"


class SwitchedNote(unittest.TestCase):
    def setUp(self):
        self.remarkable, self.state = fresh()
        svc.SETTINGS["values"]["send"] = {"Notes": True}
        svc.SETTINGS["file"] = True
        self.note = svc.VAULT / REL
        self.note.parent.mkdir(parents=True)
        self.note.write_text(TEXT, encoding="utf-8")
        self.step()                                             # sent as a PDF
        svc.api_switch(self.remarkable.docs[DOC]["id"], "notebook")
        self.step(4)

    def step(self, times=1):
        for _ in range(times):
            self.remarkable.relist()
            svc.send_notes(self.state)
            svc.edit_switch(self.state)
            svc.settle_conflicts(self.state)

    def md(self):
        return self.note.read_text(encoding="utf-8")

    def copies(self):
        return sorted(self.note.parent.glob("* (copy*).md"))

    def test_the_notebook_holds_the_notes_text(self):
        self.assertIn("A plain line.", self.remarkable.text(DOC))
        self.assertIn(REL, self.state["sent"])

    def test_an_edit_in_obsidian_reaches_the_remarkable(self):
        self.note.write_text(self.md().replace("A plain line.", "A plain line, from Obsidian."), encoding="utf-8")
        self.step(4)
        self.assertIn("from Obsidian", self.remarkable.text(DOC))

    def test_an_edit_on_the_remarkable_reaches_the_note_and_keeps_the_rest(self):
        self.remarkable.rewrites(DOC, lambda t: t.replace("item one", "item one, from the reMarkable"))
        self.step(2)
        self.assertIn("item one, from the reMarkable", self.md())
        self.assertIn("**bold**", self.md())
        self.assertFalse(self.copies())

    def test_a_page_the_remarkable_merged_by_itself_is_asked_about(self):
        known = self.state["sent"][REL]
        self.note.write_text(self.md().replace("# Plan", "# Plan, renamed in Obsidian"), encoding="utf-8")
        self.step(4)
        known["clock_to"] += 100000          # the reMarkable's counters are no higher than ours
        self.remarkable.types(DOC, lambda t: t.replace("A plain line.", "A plain line. More, typed offline."))
        self.step()
        self.assertEqual(len(self.state.get("conflicts", [])), 1)
        self.assertTrue(known.get("hold"))
        self.assertIn("typed offline", self.md())
        self.assertNotIn("renamed in Obsidian", self.md())
        self.assertIn("renamed in Obsidian", self.copies()[0].read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
