import base64
import json

from release.server import running_source
from tests import WorkflowCase, draft, pcm_values


class PreviewTests(WorkflowCase):
    def test_ordered_preview(self):
        revision = draft('with-silence')
        revision['stops'][0]['opening'].append({'id': 'pause', 'silence': 2})
        with running_source(self.source_db) as base:
            self.request(base, 'POST', '/drafts', revision)
            recorded = self.proof(base, 'with-silence', choices={'W': 'long', 'C': 'long'})
            reread = self.request(base, 'GET', '/proofs/craft/with-silence')
        preview = recorded['preview']
        expected_pcm = [11, 12, 13, 0, 0, 31, 32, 41, 42, 11, 12, 13, 61, 62, 71, 72]
        expected_intervals = [['W.open', 0, 3], ['W.pause', 3, 5], ['W.long', 5, 7], ['W.tail', 7, 9],
                              ['C.open', 9, 12], ['C.long', 12, 14], ['C.tail', 14, 16]]
        self.assertEqual(preview['frames'], 16)
        self.assertEqual(preview['sample_rate'], 8000)
        self.assertEqual(pcm_values(preview['pcm']), expected_pcm)
        self.assertEqual(base64.b64decode(preview['pcm'])[6:10], bytes(4))
        intervals = [[row['position'], row['output_start'], row['output_end']] for row in preview['entries']]
        self.assertEqual(intervals, expected_intervals)
        self.assertEqual([row['source'].get('recording') for row in preview['entries']],
                         ['E0', None, 'WL', 'WT', 'E0', 'CL', 'CT'])
        self.assertEqual(preview['entries'][1]['source'], {'silence': True})
        for index in (0, 4):
            self.assertEqual(preview['entries'][index]['source'], {'recording': 'E0', 'start': 1, 'end': 4})
        self.assertEqual(reread['approval'], recorded['approval'])
        downstream_pcm = [11, 12, 13, 0, 0, 21, 22, 41, 42, 11, 12, 13, 51, 52, 71, 72]
        later_pcm = pcm_values(reread['preview']['pcm'])
        self.assertEqual(later_pcm, downstream_pcm)
        print('POINTWISE_SCENARIO ' + json.dumps({
            'case_id': 'v1.silence_frames', 'input': {'silence_frames': 2, 'choices': {'W': 'long', 'C': 'long'}},
            'expected': {'pcm': expected_pcm, 'intervals': expected_intervals},
            'actual': {'pcm': pcm_values(preview['pcm']), 'intervals': intervals},
            'downstream_expected': downstream_pcm, 'downstream_actual': later_pcm,
            'code_paths': ['media/frames.py', 'media/audio.py', 'editor/preview.py', 'editor/drafts.py'],
            'oracle': 'Manual PCM concatenation and cumulative positions from the sample, including two zero frames.',
        }))

    def test_same_audio_distinct_origin(self):
        revision = draft('different-original')
        revision['stops'][1]['opening'] = [{'id': 'open', 'segment': 'copper-opening'}]
        with running_source(self.source_db) as base:
            registration = self.register_recording(base, 'E1', [9, 11, 12, 13, 19])
            self.assertEqual(registration, {'id': 'E1', 'frames': 5, 'usable': True})
            self.request(base, 'POST', '/segments', {'id': 'copper-opening', 'recording': 'E1', 'start': 1, 'end': 4})
            wood = self.request(base, 'GET', '/segments/shared')
            copper = self.request(base, 'GET', '/segments/copper-opening')
            self.assertEqual(wood['pcm'], copper['pcm'])
            self.assertEqual(pcm_values(copper['pcm']), [11, 12, 13])
            self.request(base, 'POST', '/drafts', revision)
            result = self.proof(base, 'different-original')['preview']
        openings = [row for row in result['entries'] if row['position'].endswith('.open')]
        self.assertEqual([(row['position'], row['source']['recording']) for row in openings], [('W.open', 'E0'), ('C.open', 'E1')])

    def test_range_rejected(self):
        invalid = draft('overrun')
        invalid['stops'][0]['opening'] = [{'id': 'open', 'recording': 'E0', 'start': 1, 'end': 6}]
        with running_source(self.source_db) as base:
            previous = self.proof(base)
            self.request(base, 'POST', '/drafts', invalid)
            response = self.proof(base, 'overrun', expect=422)
            self.assertIsNone(response['approval'])
            self.assertEqual([(issue['position'], issue['code']) for issue in response['issues']], [('W.open', 'OUT_OF_RANGE')])
            self.request(base, 'GET', '/proofs/craft/overrun', expect=404)
            self.assertEqual(self.request(base, 'GET', '/proofs/craft/sample'), previous)

    def test_unusable_or_empty(self):
        variants = [
            ('unusable', {'recording': 'hold', 'start': 0, 'end': 1}, 'INELIGIBLE_RECORDING'),
            ('empty', {'recording': 'E0', 'start': 2, 'end': 2}, 'EMPTY_RANGE'),
            ('missing', {'recording': 'E0', 'start': 1}, 'INVALID_ENDPOINT'),
            ('fraction', {'recording': 'E0', 'start': 1.5, 'end': 4}, 'INVALID_ENDPOINT'),
            ('boolean', {'recording': 'E0', 'start': True, 'end': 4}, 'INVALID_ENDPOINT'),
            ('unknown', {'recording': 'missing', 'start': 1, 'end': 4}, 'UNKNOWN_MATERIAL'),
            ('zero-silence', {'silence': 0}, 'INVALID_MATERIAL'),
        ]
        with running_source(self.source_db) as base:
            self.register_recording(base, 'hold', [12, 13], usable=False)
            self.request(base, 'POST', '/recordings', {'id': 'E0', 'pcm': 'AAA='}, expect=400)
            self.request(base, 'POST', '/recordings', {'id': 'odd', 'pcm': 'AA=='}, expect=400)
            original = self.request(base, 'GET', '/segments/shared')
            self.assertEqual(pcm_values(original['pcm']), [11, 12, 13])
            self.request(base, 'POST', '/segments', {'id': 'bad', 'recording': 'hold', 'start': 0, 'end': 1}, expect=400)
            self.request(base, 'GET', '/segments/bad', expect=404)
            self.request(base, 'POST', '/audio/slice', {'recording': 'unknown', 'start': 0, 'end': 1}, expect=404)
            for revision, selector, code in variants:
                with self.subTest(revision=revision):
                    invalid = draft(revision)
                    invalid['stops'][1]['opening'] = [{'id': 'open', **selector}]
                    self.request(base, 'POST', '/drafts', invalid)
                    response = self.proof(base, revision, expect=422)
                    self.assertEqual([(issue['position'], issue['code']) for issue in response['issues']], [('C.open', code)])
                    self.assertIsNone(response['approval'])

    def test_invalid_continuation(self):
        invalid = draft('bad-return')
        invalid['stops'][0]['resume'] = 'next-stop'
        invalid['stops'][1]['choices']['long'] = [{'id': 'long', 'segment': 'unrecorded'}]
        with running_source(self.source_db) as base:
            self.request(base, 'POST', '/drafts', invalid)
            rejection = self.proof(base, 'bad-return', choices={'W': 'short', 'C': 'short'}, expect=422)
        self.assertIsNone(rejection['approval'])
        self.assertEqual([(row['position'], row['code']) for row in rejection['issues']],
                         [('W', 'INVALID_CONTINUATION'), ('C.long', 'UNKNOWN_MATERIAL')])
