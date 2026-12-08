import os
import tempfile
import unittest

from notes.store import NoteStore, NotFound


class StoreTest(unittest.TestCase):
    def test_add_and_get(self):
        store = NoteStore()
        note = store.add("Groceries", "milk")
        self.assertEqual(note.id, 1)
        self.assertEqual(store.get(1).body, "milk")
        self.assertTrue(note.created_at.endswith("Z"))

    def test_empty_title_rejected(self):
        with self.assertRaises(ValueError):
            NoteStore().add("   ")

    def test_list_is_ordered_by_id(self):
        store = NoteStore()
        store.add("a")
        store.add("b")
        self.assertEqual([n.title for n in store.list()], ["a", "b"])

    def test_update_and_delete(self):
        store = NoteStore()
        store.add("a")
        store.update(1, body="new")
        self.assertEqual(store.get(1).body, "new")
        store.delete(1)
        with self.assertRaises(NotFound):
            store.get(1)

    def test_persists_to_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "notes.json")
            store = NoteStore(path)
            store.add("kept", "body")
            again = NoteStore(path)
            self.assertEqual(again.get(1).title, "kept")
            self.assertEqual(again.add("next").id, 2)


if __name__ == "__main__":
    unittest.main()
