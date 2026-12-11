"""Joining two edits of one text (merge3), and reading numbered lists the way the reMarkable counts them."""
import unittest

from fake_remarkable import svc

BASE = "# Title\none\ntwo\nthree"


class Merge(unittest.TestCase):
    def test_different_lines_are_joined(self):
        self.assertEqual(svc.merge3(BASE, BASE.replace("one", "one, ours"), BASE.replace("three", "three, theirs")),
                         "# Title\none, ours\ntwo\nthree, theirs")

    def test_the_same_line_changed_two_ways_is_not_joined(self):
        self.assertIsNone(svc.merge3(BASE, BASE.replace("two", "two A"), BASE.replace("two", "two B")))

    def test_the_same_change_on_both_sides_is_kept_once(self):
        same = BASE.replace("two", "two, both")
        self.assertEqual(svc.merge3(BASE, same, same), same)

    def test_a_line_added_and_a_line_removed(self):
        ours = BASE.replace("one", "one\nadded")
        theirs = BASE.replace("\nthree", "")
        self.assertEqual(svc.merge3(BASE, ours, theirs), "# Title\none\nadded\ntwo")


class Lists(unittest.TestCase):
    def read_back(self, text):
        return svc.page_text(svc.page_with_text(text, "00000000-0000-4000-8000-000000000001"))[0]

    def test_a_list_is_numbered_in_order(self):
        self.assertEqual(self.read_back("1. a\n1. b\n1. c"), "1. a\n2. b\n3. c")

    def test_a_plain_line_starts_the_count_again(self):
        self.assertEqual(self.read_back("1. a\n2. b\nplain\n3. c"), "1. a\n2. b\nplain\n1. c")


if __name__ == "__main__":
    unittest.main()
