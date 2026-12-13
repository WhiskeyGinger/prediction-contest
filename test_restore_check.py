import unittest
import restore_check as R

SNAP = {'taken_at': 't', 'roles': [{'id': 'r1', 'name': 'Mod', 'raw_permissions': '8'}],
        'channels': [{'id': 'c1', 'name': 'general', 'type': 'text', 'category': 'COMMUNITY', 'parent_id': 'k1', 'topic': 'hi',
                      'raw_overwrites': [{'id': 'g', 'type': 0, 'allow': '0', 'deny': '2048'}]},
                     {'id': 'c2', 'name': 'gone', 'type': 'text', 'category': None, 'parent_id': None, 'topic': None, 'raw_overwrites': []}]}


class Restore(unittest.TestCase):
    def test_restorable(self):
        self.assertEqual(R.restorable(SNAP), '')
        self.assertIn('exact', R.restorable({'channels': [{'id': 'x', 'overwrites': []}], 'roles': []}))

    def test_identical_is_empty(self):
        live = [{'id': 'c1', 'name': 'general', 'parent_id': 'k1', 'topic': 'hi', 'permission_overwrites': [{'id': 'g', 'type': 0, 'allow': '0', 'deny': '2048'}]},
                {'id': 'c2', 'name': 'gone', 'parent_id': None, 'topic': None, 'permission_overwrites': []}]
        self.assertEqual(R.diff(SNAP, live, [{'id': 'r1', 'name': 'Mod', 'permissions': '8'}]), [])

    def test_changes_found(self):
        live = [{'id': 'c1', 'name': 'general-chat', 'parent_id': 'k2', 'topic': 'hi', 'permission_overwrites': []},
                {'id': 'c9', 'name': 'new', 'parent_id': None, 'permission_overwrites': []}]
        kinds = [k for k, _, _ in R.diff(SNAP, live, [])]
        self.assertEqual(kinds, ['rename', 'move', 'permissions', 'recreate', 'new-since-backup', 'recreate-role'])


if __name__ == '__main__':
    unittest.main()
