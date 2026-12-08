import json
from copy import deepcopy

from play.choice import InvalidChoice
from release.server import running_source
from tests import WorkflowCase, draft, fixture, pcm_values


class PlaybackTests(WorkflowCase):
    def _start_current(self, revision='sample'):
        with running_source(self.source_db) as base:
            release = self.issue(base, revision)
            package = self.pickup(base, release)
        self.install(package)
        self.site('start', release_id=release)
        return package

    def test_shared_intro_offline(self):
        self._start_current()
        marker = 'STOP_BRANCH_MISMATCH'
        expected = [('W.open', 'E0', [11, 12, 13]), ('W.long', 'WL', [31, 32]), ('W.tail', 'WT', [41, 42]),
                    ('C.open', 'E0', [11, 12, 13]), ('C.long', 'CL', [61, 62]), ('C.tail', 'CT', [71, 72])]
        actual = []
        for index, stop in ((0, 'W'), (3, 'C')):
            for part_index in range(index, index + 3):
                if part_index == index + 1:
                    self.wait(stop, marker=marker)
                    self.site('choose', choice='long')
                position, original, values = expected[part_index]
                row = self.play(position, original, marker=marker)
                samples = pcm_values(row['pcm'])
                self.assertEqual(samples, values, marker)
                self.assertEqual(row['seq'], part_index + 1, marker)
                expected_span = (1, 4) if part_index == index else (0, 2)
                self.assertEqual((row['source']['start'], row['source']['end']), expected_span, marker)
                actual.append(row)
        self.assertEqual(self.site('advance')['status'], 'completed', marker)
        self.assertEqual(self.site('status')['emissions'], actual, marker)
        record = self.site('close')
        self.assertEqual(record['emissions'], actual)
        archive = self.site('lookup')
        self.assertEqual(archive, record)
        print('POINTWISE_SCENARIO ' + json.dumps({
            'case_id': 'v5.branch_return', 'input': {'choices': {'W': 'long', 'C': 'long'}},
            'expected': expected,
            'actual': [[row['position'], row['source']['recording'], pcm_values(row['pcm'])] for row in actual],
            'downstream_expected': [[position, original] for position, original, _ in expected],
            'downstream_actual': [[row['position'], row['source']['recording']] for row in archive['provenance']],
            'code_paths': ['release/bundles.py', 'play/session.py', 'play/journal.py', 'record/provenance.py'],
            'oracle': 'Six outcomes listed directly from the sample manuscript and its source frames.',
        }))

    def test_invalid_choice(self):
        self._start_current()
        with self.assertRaises(InvalidChoice):
            self.site('choose', choice='long')
        self.play_wood()
        self.play('C.open', 'E0')
        self.wait('C')
        before = self.site('status')
        self.assertEqual(before['session']['status'], 'waiting')
        self.assertEqual([row['position'] for row in before['emissions']], ['W.open', 'W.long', 'W.tail', 'C.open'])
        for invalid in ('unknown', ['short'], None):
            with self.subTest(choice=invalid), self.assertRaises(InvalidChoice):
                self.site('choose', choice=invalid)
            self.assertEqual(self.site('status'), before)
        self.wait('C')
        self.site('choose', choice='short')
        self.assertEqual(self.site('status')['emissions'], before['emissions'])
        short = self.play('C.short', 'CS')
        tail = self.play('C.tail', 'CT')
        self.assertEqual((pcm_values(short['pcm']), pcm_values(tail['pcm'])), ([51, 52], [71, 72]))
        self.assertEqual(self.site('status')['emissions'], before['emissions'] + [short, tail])
        self.assertEqual(self.site('advance')['status'], 'completed')

    def test_legacy_linear(self):
        old_bundle = fixture('legacy-bundle.json')
        self.assertEqual(self.install(old_bundle), {'release_id': 'R0', 'version': 1})
        self.site('start', release_id='R0')
        with self.assertRaises(InvalidChoice):
            self.site('choose', choice='short')
        opening = self.play('W.open', 'E0')
        tail = self.play('W.tail', 'WT')
        self.assertEqual(opening['source'], {'recording': 'E0', 'start': 1, 'end': 4})
        self.assertEqual((pcm_values(opening['pcm']), pcm_values(tail['pcm'])), ([11, 12, 13], [41, 42]))
        self.assertEqual(self.site('advance')['status'], 'completed')
        self.assertEqual(self.site('close')['emissions'], [opening, tail])

    def test_incomplete_package_preserves_installed_release(self):
        package = self._start_current()
        malformed = deepcopy(package)
        malformed['stops'][1]['choices']['long'] = []
        with self.assertRaisesRegex(ValueError, 'playback block'):
            self.install(malformed)
        changed = deepcopy(package)
        changed['stops'][1]['choices']['long'][0]['pcm'] = 'KQAqAA=='
        with self.assertRaisesRegex(ValueError, 'fixed package conflict'):
            self.install(changed)
        damaged = deepcopy(package)
        damaged['stops'][1]['opening'][0]['frames'] = 2
        with self.assertRaisesRegex(ValueError, 'frame count'):
            self.install(damaged)
        self.play_wood()
        self.play('C.open', 'E0')
        self.wait('C')
        self.site('choose', choice='long')
        self.assertEqual(pcm_values(self.play('C.long', 'CL')['pcm']), [61, 62])
        self.play('C.tail', 'CT')
        self.assertEqual(self.site('advance')['status'], 'completed')

    def test_multiple_parts_before_and_after_choice(self):
        revision = draft('extended')
        wood = revision['stops'][0]
        wood['opening'].append({'id': 'pause', 'silence': 2})
        wood['choices']['long'].append({'id': 'detail', 'recording': 'WL', 'start': 1, 'end': 2})
        wood['body'].append({'id': 'exit', 'silence': 1})
        with running_source(self.source_db) as base:
            self.request(base, 'POST', '/drafts', revision)
        self._start_current('extended')
        self.play('W.open', 'E0')
        self.assertEqual(self.play('W.pause', None)['source'], {'silence': True})
        self.wait('W')
        self.site('choose', choice='long')
        self.play('W.long', 'WL')
        self.assertEqual(pcm_values(self.play('W.detail', 'WL')['pcm']), [32])
        self.play('W.tail', 'WT')
        self.assertEqual(pcm_values(self.play('W.exit', None)['pcm']), [0])
        self.play('C.open', 'E0')
        self.wait('C')
        self.site('choose', choice='short')
        self.play('C.short', 'CS')
        self.play('C.tail', 'CT')
        self.assertEqual(self.site('advance')['status'], 'completed')
