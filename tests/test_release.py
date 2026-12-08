from release.server import initialize_source, running_source
from tests import WorkflowCase, draft, pcm_values


class ReleaseTests(WorkflowCase):
    def test_pinned_pickup(self):
        with running_source(self.source_db) as base:
            first = self.issue(base)
            package = self.pickup(base, first)
            edit = draft('new-opening')
            edit['stops'][1]['opening'][0]['segment'] = 'copper-tail'
            self.request(base, 'POST', '/drafts', edit)
            second = self.issue(base, 'new-opening')
            newer = self.pickup(base, second)
            self.assertEqual((first, second), ('R1', 'R2'))
            self.assertEqual((package['revision'], newer['revision']), ('sample', 'new-opening'))
            self.assertEqual(pcm_values(package['stops'][1]['opening'][0]['pcm']), [11, 12, 13])
            self.assertEqual(pcm_values(newer['stops'][1]['opening'][0]['pcm']), [71, 72])
            self.assertEqual(self.pickup(base, first), package)
            self.assertEqual(self.request(base, 'GET', f'/releases/{first}/pickups')['pickups'], [1, 3])

    def test_unknown_release(self):
        with running_source(self.source_db) as base:
            release = self.issue(base)
            self.pickup(base, release)
            self.assertEqual(self.request(base, 'POST', '/releases/R01/pickup', expect=404)['error'], 'NOT_FOUND')
            self.assertEqual(self.request(base, 'POST', '/releases/R404/pickup', expect=404)['error'], 'NOT_FOUND')
            self.assertEqual(self.request(base, 'GET', f'/releases/{release}/pickups')['pickups'], [1])

    def test_unapproved_revision(self):
        with running_source(self.source_db) as base:
            approval = self.proof(base)['approval']
            first = self.issue(base, approval=approval)
            original = self.pickup(base, first)
            self.request(base, 'POST', '/drafts', draft('unapproved'))
            self.assertIsNone(self.proof(base, 'unapproved', confirm=False)['approval'])
            rejection = self.request(base, 'POST', '/releases', {
                'guide': 'craft', 'revision': 'unapproved', 'approval': approval,
            }, expect=409)
            self.assertEqual(rejection['error'], 'UNAPPROVED_REVISION')
            self.assertNotIn('release_id', rejection)
            self.assertEqual(self.pickup(base, first), original)
            self.assertEqual(self.issue(base, 'unapproved'), 'R2')

    def test_initialization_preserves_edit(self):
        self.source_db = self.root / 'existing.sqlite'
        initialize_source(self.source_db)
        edited_sample = draft('sample')
        edited_sample['stops'][0]['opening'].append({'id': 'quiet', 'silence': 1})
        with running_source(self.source_db) as base:
            self.register_recording(base, 'E0', [9, 110, 120, 130, 19])
            self.request(base, 'POST', '/drafts', edited_sample)
            self.request(base, 'GET', '/segments/shared', expect=404)
        initialize_source(self.source_db, samples=True)
        with running_source(self.source_db) as base:
            first = self.issue(base)
            initial = self.pickup(base, first)
            edit = draft('staff-edit')
            edit['stops'].reverse()
            self.request(base, 'POST', '/drafts', edit)
        initialize_source(self.source_db, samples=True)
        initialize_source(self.source_db, samples=True)
        with running_source(self.source_db) as base:
            self.assertEqual(self.request(base, 'GET', '/drafts/craft/sample'), edited_sample)
            self.assertEqual(self.request(base, 'GET', '/drafts/craft/staff-edit'), edit)
            self.assertEqual(pcm_values(self.request(base, 'GET', '/segments/shared')['pcm']), [110, 120, 130])
            self.assertEqual(pcm_values(self.request(base, 'GET', '/segments/copper-tail')['pcm']), [71, 72])
            self.assertEqual(self.pickup(base, first), initial)
            self.assertEqual(self.request(base, 'GET', f'/releases/{first}/pickups')['pickups'], [1, 2])
            self.assertEqual(self.issue(base, 'staff-edit'), 'R2')
