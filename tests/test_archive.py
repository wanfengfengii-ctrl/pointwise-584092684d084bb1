from play.console import initialize_site
from record.closeout import SessionNotCompleted
from record.lookup import UnknownArchivedSession
from release.server import running_source
from tests import WorkflowCase, draft, fixture


class ArchiveTests(WorkflowCase):
    def test_close_requires_completed_session(self):
        with running_source(self.source_db) as base:
            release = self.issue(base)
            package = self.pickup(base, release)
        self.install(package)
        self.site('start', release_id=release)
        self.play_wood()
        self.play('C.open', 'E0')
        self.wait('C')
        before = self.site('status')
        with self.assertRaises(SessionNotCompleted):
            self.site('close')
        with self.assertRaises(UnknownArchivedSession):
            self.site('lookup')
        self.assertEqual(self.site('status'), before)
        self.site('choose', choice='short')
        after = [self.play('C.short', 'CS'), self.play('C.tail', 'CT')]
        self.assertEqual(self.site('status')['session']['status'], 'completed')
        archived = self.site('close')
        self.assertEqual(archived['emissions'], before['emissions'] + after)
        self.assertEqual(self.site('lookup'), archived)
        self.assertEqual(self.site('close'), archived)

    def test_coherent_origin(self):
        modified = draft('two-originals')
        modified['stops'][1]['opening'] = [{'id': 'open', 'recording': 'E1', 'start': 1, 'end': 4}]
        with running_source(self.source_db) as base:
            self.register_recording(base, 'E1', [9, 11, 12, 13, 19])
            self.request(base, 'POST', '/drafts', modified)
            release = self.issue(base, 'two-originals')
            package = self.pickup(base, release)
        self.install(package)
        self.site('start', release_id=release)
        self.play_wood()
        self.play('C.open', 'E1')
        self.wait('C')
        self.site('choose', choice='short')
        self.play('C.short', 'CS')
        self.play('C.tail', 'CT')
        closed = self.site('close')
        result = self.site('lookup')
        self.assertEqual(closed, result)
        rows = result['emissions']
        self.assertEqual(rows[0]['pcm'], rows[3]['pcm'])
        self.assertEqual(rows[0]['source'], {'recording': 'E0', 'start': 1, 'end': 4})
        self.assertEqual(rows[3]['source'], {'recording': 'E1', 'start': 1, 'end': 4})
        self.assertEqual([entry['seq'] for entry in result['provenance']], [1, 2, 3, 4, 5, 6])
        self.assertEqual([(entry['position'], entry['source']['recording']) for entry in result['provenance']],
                         [('W.open', 'E0'), ('W.long', 'WL'), ('W.tail', 'WT'),
                          ('C.open', 'E1'), ('C.short', 'CS'), ('C.tail', 'CT')])

    def test_legacy_record(self):
        original = self.site('lookup', 'H0')
        self.assertEqual(original, fixture('legacy-archive.json'))
        old_release = fixture('legacy-bundle.json')
        self.install(old_release)
        self.site('start', 'old-visit', release_id=old_release['release_id'])
        self.play('W.open', 'E0', session='old-visit')
        self.play('W.tail', 'WT', session='old-visit')
        finished = self.site('close', 'old-visit')
        revision = draft('reordered')
        revision['stops'].reverse()
        with running_source(self.source_db) as base:
            self.request(base, 'POST', '/drafts', revision)
            current = self.issue(base, 'reordered')
            package = self.pickup(base, current)
        self.install(package)
        self.site('start', 'new-visit', release_id=current)
        self.play('C.open', 'E0', session='new-visit')
        initialize_site(self.desk_db, samples=True)
        initialize_site(self.desk_db, samples=True)
        self.assertEqual(self.site('lookup', 'H0'), original)
        self.assertEqual(self.site('lookup', 'old-visit'), finished)
        self.assertEqual(self.site('close', 'H0'), original)
        with self.assertRaises(UnknownArchivedSession):
            self.site('lookup', 'unknown')
