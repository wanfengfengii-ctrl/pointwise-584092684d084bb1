import argparse
import base64
import json
import sqlite3
import struct
import sys
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from play.choice import InvalidChoice
from play.install import create_install_table, install_bundle
from play.journal import create_journal_table, read_emissions
from play.session import (
    advance_session, choose_in_session, create_session_table, get_session, session_transaction, start_session,
)
from record.archive import create_archive_table, load_archive, store_archive
from record.closeout import SessionNotCompleted, close_session
from record.lookup import UnknownArchivedSession, lookup_session
from record.provenance import ProvenanceMismatch

_SAMPLES = Path(__file__).resolve().parents[1] / 'samples'
_ACTIONS = ('install', 'start', 'advance', 'choose', 'status', 'close', 'lookup')


def _connect(path: str | Path) -> sqlite3.Connection:
    db = sqlite3.connect(path, isolation_level=None)
    db.execute('PRAGMA foreign_keys = ON')
    return db


def initialize_site(path: str | Path, *, samples: bool = False) -> None:
    with closing(_connect(path)) as db, session_transaction(db, write=True):
        create_install_table(db)
        create_session_table(db)
        create_journal_table(db)
        create_archive_table(db)
        if samples:
            bundle = json.loads((_SAMPLES / 'legacy-bundle.json').read_text(encoding='utf-8'))
            archive = json.loads((_SAMPLES / 'legacy-archive.json').read_text(encoding='utf-8'))
            install_bundle(db, bundle, keep_existing=True)
            store_archive(db, archive)


def _text(payload: dict, field: str) -> str:
    value = payload.get(field)
    if not isinstance(value, str) or not value:
        raise ValueError(f'{field} must be nonempty text')
    return value


def _start(db: sqlite3.Connection, session_id: str, release_id: str) -> dict:
    try:
        load_archive(db, session_id)
    except KeyError:
        return start_session(db, session_id, release_id).document()
    raise ValueError(f'session {session_id} is already archived')


def run_site_action(path: str | Path, action: str, payload: dict) -> dict:
    if action not in _ACTIONS:
        raise ValueError(f'unknown site action {action}')
    if not isinstance(payload, dict):
        raise ValueError('site action requires a JSON object')
    write = action not in ('status', 'lookup')
    with closing(_connect(path)) as db, session_transaction(db, write=write):
        if action == 'install':
            bundle = install_bundle(db, payload)
            return {'release_id': bundle.release_id, 'version': bundle.version}
        session_id = _text(payload, 'session')
        if action == 'start':
            return _start(db, session_id, _text(payload, 'release_id'))
        if action == 'advance':
            return advance_session(db, session_id)
        if action == 'choose':
            return choose_in_session(db, session_id, payload.get('choice')).document()
        if action == 'status':
            return {'session': get_session(db, session_id).document(), 'emissions': read_emissions(db, session_id)}
        if action == 'close':
            return close_session(db, session_id)
        return lookup_session(db, session_id)


def _scenario_condition(condition: bool, message: str) -> None:
    if not condition:
        raise SystemExit(message)


def _demo() -> None:
    from release.server import initialize_source, request_source, running_source

    with TemporaryDirectory(prefix='craft-guide-') as directory:
        source = Path(directory) / 'source.sqlite'
        desk = Path(directory) / 'desk.sqlite'
        initialize_source(source, samples=True)
        initialize_site(desk, samples=True)
        with running_source(source) as base:
            def post(path: str, payload: dict) -> dict:
                status, response = request_source(base, 'POST', path, payload)
                if not 200 <= status < 300:
                    raise RuntimeError(f'{path} returned HTTP {status}: {response}')
                return response

            proof = post('/proofs', {'guide': 'craft', 'revision': 'sample', 'confirm': True,
                                    'choices': {'W': 'long', 'C': 'long'}})
            expected_pcm = [11, 12, 13, 31, 32, 41, 42, 11, 12, 13, 61, 62, 71, 72]
            preview = proof['preview']
            pcm = list(struct.unpack('<14h', base64.b64decode(preview['pcm']))) if preview['frames'] == 14 else []
            _scenario_condition(pcm == expected_pcm, 'SAMPLE_PREVIEW_MISMATCH')
            release = post('/releases', {'guide': 'craft', 'revision': 'sample', 'approval': proof['approval']})
            package = post(f'/releases/{release["release_id"]}/pickup', {})

        run_site_action(desk, 'install', package)
        session = {'session': 'demo'}
        run_site_action(desk, 'start', {**session, 'release_id': release['release_id']})
        expected = [['W.open', 'E0'], ['W.long', 'WL'], ['W.tail', 'WT'],
                    ['C.open', 'E0'], ['C.long', 'CL'], ['C.tail', 'CT']]
        played = []

        def play_part(index: int) -> None:
            response = run_site_action(desk, 'advance', session)
            emission = response.get('emission', {})
            actual = [emission.get('position'), emission.get('source', {}).get('recording')]
            _scenario_condition(actual == expected[index], f'STOP_BRANCH_MISMATCH expected={expected[index]} actual={actual}')
            played.append(emission)

        for index, stop in ((0, 'W'), (3, 'C')):
            play_part(index)
            waiting = run_site_action(desk, 'advance', session)
            _scenario_condition(waiting.get('stop') == stop and waiting['status'] == 'waiting',
                                f'STOP_BRANCH_MISMATCH expected wait at {stop}, result={waiting}')
            run_site_action(desk, 'choose', {**session, 'choice': 'long'})
            play_part(index + 1)
            play_part(index + 2)
        output = b''.join(base64.b64decode(emission['pcm']) for emission in played)
        _scenario_condition(output == struct.pack('<14h', *expected_pcm), 'STOP_BRANCH_MISMATCH frozen PCM differs')
        _scenario_condition(run_site_action(desk, 'advance', session)['status'] == 'completed',
                            'STOP_BRANCH_MISMATCH route did not finish after the copper tail')
        record = run_site_action(desk, 'close', session)
        retrieved = run_site_action(desk, 'lookup', session)
        expected_provenance = [{'seq': row['seq'], 'position': row['position'], 'frames': row['frames'],
                                'source': row['source']} for row in played]
        _scenario_condition(record == retrieved and record['emissions'] == played and
                            retrieved['provenance'] == expected_provenance, 'ARCHIVE_MISMATCH')
        actual = [[row['position'], row['source']['recording']] for row in played]
        archived = [[row['position'], row['source']['recording']] for row in retrieved['provenance']]
        print('POINTWISE_SCENARIO ' + json.dumps({
            'case_id': 'v5.frozen_branches',
            'input': {'release_id': release['release_id'], 'choices': {'W': 'long', 'C': 'long'}},
            'expected': expected, 'actual': actual,
            'downstream_expected': expected, 'downstream_actual': archived,
            'code_paths': ['release/bundles.py', 'play/session.py', 'play/emission.py', 'record/closeout.py'],
            'oracle': 'Hand-enumerated stop, source and PCM order from the two-stop workday sample.',
        }, ensure_ascii=False))


def main() -> None:
    parser = argparse.ArgumentParser(description='Offline museum guide station')
    parser.add_argument('action', choices=('init', 'demo', *_ACTIONS))
    parser.add_argument('--db')
    parser.add_argument('--samples', action='store_true')
    inputs = parser.add_mutually_exclusive_group()
    inputs.add_argument('--json', dest='json_value')
    inputs.add_argument('--file', type=Path)
    args = parser.parse_args()
    if args.action == 'demo':
        _demo()
        return
    if args.db is None:
        parser.error('--db is required for station actions')
    if args.action == 'init':
        initialize_site(args.db, samples=args.samples)
        return
    if args.file is None and args.json_value is None:
        parser.error('provide --json or --file')
    try:
        data = args.file.read_text(encoding='utf-8') if args.file else args.json_value
        result = run_site_action(args.db, args.action, json.loads(data))
    except (KeyError, ValueError, OSError) as exc:
        errors = {UnknownArchivedSession: 'UNKNOWN_ARCHIVE', SessionNotCompleted: 'SESSION_NOT_COMPLETED',
                  InvalidChoice: 'INVALID_CHOICE', ProvenanceMismatch: 'PROVENANCE_MISMATCH'}
        print(json.dumps({'error': errors.get(type(exc), 'ACTION_REJECTED'), 'message': str(exc)}), file=sys.stderr)
        raise SystemExit(2) from exc
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()
