import base64
import json
import struct
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from play.console import initialize_site, run_site_action
from release.server import initialize_source, request_source

SAMPLES = Path(__file__).resolve().parents[1] / 'samples'


def fixture(name: str) -> dict:
    return json.loads((SAMPLES / name).read_text(encoding='utf-8'))


def draft(revision: str) -> dict:
    value = fixture('workday.json')['draft']
    value['revision'] = revision
    return value


def pcm_values(encoded: str) -> list[int]:
    return [value for (value,) in struct.iter_unpack('<h', base64.b64decode(encoded, validate=True))]


class WorkflowCase(unittest.TestCase):
    def setUp(self) -> None:
        workspace = self.enterContext(TemporaryDirectory(prefix='craft-guide-test-'))
        self.root = Path(workspace)
        self.source_db = self.root / 'source.sqlite'
        self.desk_db = self.root / 'desk.sqlite'
        initialize_source(self.source_db, samples=True)
        initialize_site(self.desk_db, samples=True)

    def request(self, base, method, path, body=None, *, expect=200):
        status, response = request_source(base, method, path, body)
        self.assertEqual(status, expect, (method, path, response))
        return response

    def proof(self, base, revision='sample', *, confirm=True, choices=None, expect=200):
        body = {'guide': 'craft', 'revision': revision, 'confirm': confirm}
        if choices is not None:
            body['choices'] = choices
        return self.request(base, 'POST', '/proofs', body, expect=expect)

    def issue(self, base, revision='sample', approval=None):
        if approval is None:
            approval = self.proof(base, revision)['approval']
        return self.request(base, 'POST', '/releases', {
            'guide': 'craft', 'revision': revision, 'approval': approval,
        }, expect=201)['release_id']

    def pickup(self, base, release_id):
        return self.request(base, 'POST', f'/releases/{release_id}/pickup')

    def register_recording(self, base, recording, samples, *, usable=True):
        pcm = base64.b64encode(struct.pack(f'<{len(samples)}h', *samples)).decode('ascii')
        return self.request(base, 'POST', '/recordings', {'id': recording, 'pcm': pcm, 'usable': usable})

    def site(self, action, session='walk', **fields):
        return run_site_action(self.desk_db, action, {'session': session, **fields})

    def install(self, payload):
        return run_site_action(self.desk_db, 'install', payload)

    def play(self, position, recording, *, session='walk', marker='unexpected playback'):
        result = self.site('advance', session)
        self.assertEqual(result['status'], 'played', f'{marker}: {result}')
        emission = result['emission']
        actual = [emission['position'], emission['source'].get('recording')]
        self.assertEqual(actual, [position, recording], marker)
        return emission

    def wait(self, stop, *, session='walk', marker='unexpected waiting position'):
        result = self.site('advance', session)
        self.assertEqual((result['status'], result.get('stop')), ('waiting', stop), marker)
        self.assertEqual(result['options'], ['long', 'short'])
        return result

    def play_wood(self, *, session='walk'):
        self.play('W.open', 'E0', session=session)
        self.wait('W', session=session)
        self.site('choose', session, choice='long')
        self.play('W.long', 'WL', session=session)
        self.play('W.tail', 'WT', session=session)
