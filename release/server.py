import argparse
import json
import sqlite3
import struct
from contextlib import closing, contextmanager
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from urllib.error import HTTPError
from urllib.parse import unquote, urlsplit
from urllib.request import Request, urlopen

from editor.drafts import DraftRevision, create_draft_tables, load_draft, load_proof, save_draft, save_proof
from editor.preview import render_preview
from editor.stops import StopError, parse_stops, require_label
from editor.validation import ProofResult, validate_draft
from media.audio import decode_pcm
from media.catalog import create_recording_table, register_recording
from media.segments import create_segment_table, read_segment, read_source, register_segment
from release.approval import UnapprovedRevision, create_approval_table, find_approval, record_approval
from release.bundles import encode_bundle
from release.catalog import create_release_table, issue_release
from release.pickup import create_pickup_table, list_pickups, pickup_bundle

_SAMPLE = Path(__file__).resolve().parents[1] / 'samples' / 'workday.json'
_MAX_REQUEST_BYTES = 2_000_000


def _connect(path: str | Path) -> sqlite3.Connection:
    db = sqlite3.connect(path, isolation_level=None)
    db.execute('PRAGMA foreign_keys = ON')
    return db


def initialize_source(path: str | Path, *, samples: bool = False) -> None:
    with closing(_connect(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        create_recording_table(db)
        create_segment_table(db)
        create_draft_tables(db)
        create_approval_table(db)
        create_release_table(db)
        create_pickup_table(db)
        if samples:
            seed = json.loads(_SAMPLE.read_text(encoding='utf-8'))
            for entry in seed['recordings']:
                values = entry['samples']
                pcm = struct.pack(f'<{len(values)}h', *values)
                register_recording(db, entry['id'], pcm, keep_existing=True)
            for entry in seed['segments']:
                register_segment(db, entry['id'], entry['recording'], entry['start'], entry['end'], keep_existing=True)
            save_draft(db, DraftRevision(**seed['draft']), keep_existing=True)


def _required(body: dict, field: str):
    if field not in body:
        raise ValueError(f'missing request field {field}')
    return body[field]


def _revision(body: dict) -> tuple[str, str]:
    return require_label(body.get('guide'), 'guide'), require_label(body.get('revision'), 'revision')


def _run_proof(db: sqlite3.Connection, body: dict) -> tuple[int, dict]:
    guide, revision = _revision(body)
    confirm = body.get('confirm', False)
    if type(confirm) is not bool:
        raise ValueError('confirm must be boolean')
    choices = body.get('choices', {})
    if not isinstance(choices, dict):
        raise ValueError('choices must be an object')
    draft = load_draft(db, guide, revision)
    proof = validate_draft(db, draft)
    if proof.issues:
        return 422, {'error': 'PROOF_REJECTED', 'issues': [asdict(issue) for issue in proof.issues], 'approval': None}
    preview = render_preview(proof, choices)
    save_proof(db, draft, proof.material)
    approval = record_approval(db, guide, revision) if confirm else find_approval(db, guide, revision)
    return 200, {'guide': guide, 'revision': revision, 'approval': approval.id if approval else None,
                 'preview': preview.document()}


def _read_proof(db: sqlite3.Connection, guide: str, revision: str) -> dict:
    draft = load_draft(db, guide, revision)
    material = load_proof(db, guide, revision)
    preview = render_preview(ProofResult(parse_stops(draft.stops), material, ()))
    approval = find_approval(db, guide, revision)
    return {'guide': guide, 'revision': revision, 'approval': approval.id if approval else None,
            'preview': preview.document()}


class SourceHandler(BaseHTTPRequestHandler):
    def _body(self) -> dict:
        length = int(self.headers.get('Content-Length', '0'))
        if not 0 <= length <= _MAX_REQUEST_BYTES:
            raise ValueError('invalid request body length')
        data = {} if length == 0 else json.loads(self.rfile.read(length))
        if not isinstance(data, dict):
            raise ValueError('request must be a JSON object')
        return data

    def _get(self, db: sqlite3.Connection, route: tuple[str, ...]) -> tuple[int, dict]:
        match route:
            case ('segments', segment_id):
                return 200, read_segment(db, segment_id).document()
            case ('drafts', guide, revision):
                return 200, load_draft(db, guide, revision).document()
            case ('proofs', guide, revision):
                return 200, _read_proof(db, guide, revision)
            case ('releases', release_id, 'pickups'):
                return 200, {'release_id': release_id, 'pickups': list_pickups(db, release_id)}
            case _:
                raise KeyError('unknown source route')

    def _post(self, db: sqlite3.Connection, route: tuple[str, ...], body: dict) -> tuple[int, dict]:
        match route:
            case ('recordings',):
                recording = register_recording(db, body.get('id'), decode_pcm(body.get('pcm')), body.get('usable', True))
                return 200, recording.metadata()
            case ('segments',):
                segment = register_segment(db, body.get('id'), body.get('recording'), body.get('start'), body.get('end'))
                return 200, segment.document()
            case ('audio', 'slice'):
                return 200, read_source(db, body.get('recording'), body.get('start'), body.get('end')).document()
            case ('drafts',):
                guide, revision = _revision(body)
                draft = save_draft(db, DraftRevision(guide, revision, _required(body, 'stops')))
                return 200, draft.document()
            case ('proofs',):
                return _run_proof(db, body)
            case ('releases',):
                guide, revision = _revision(body)
                release = issue_release(db, guide, revision, _required(body, 'approval'))
                return 201, release.metadata()
            case ('releases', release_id, 'pickup'):
                return 200, json.loads(encode_bundle(pickup_bundle(db, release_id)))
            case _:
                raise KeyError('unknown source route')

    def _handle(self, *, write: bool) -> None:
        try:
            path = urlsplit(self.path).path.strip('/')
            route = tuple(unquote(part) for part in path.split('/'))
            body = self._body() if write else {}
            with closing(_connect(self.server.db_path)) as db, db:
                db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
                if write:
                    status, result = self._post(db, route, body)
                else:
                    status, result = self._get(db, route)
        except UnapprovedRevision as exc:
            status, result = 409, {'error': 'UNAPPROVED_REVISION', 'message': str(exc)}
        except StopError as exc:
            status, result = 400, {'error': 'INVALID_STOP', 'position': exc.position, 'message': str(exc)}
        except KeyError as exc:
            status, result = 404, {'error': 'NOT_FOUND', 'message': str(exc.args[0])}
        except (ValueError, OverflowError) as exc:
            status, result = 400, {'error': 'INVALID_REQUEST', 'message': str(exc)}
        encoded = json.dumps(result, ensure_ascii=True).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)

    def do_GET(self) -> None:
        self._handle(write=False)

    def do_POST(self) -> None:
        self._handle(write=True)

    def log_message(self, format: str, *args) -> None:
        if self.server.log_requests:
            super().log_message(format, *args)


class _SourceServer(ThreadingHTTPServer):
    def __init__(self, path: str | Path, port: int, *, log_requests: bool):
        self.db_path = path
        self.log_requests = log_requests
        super().__init__(('127.0.0.1', port), SourceHandler)


def serve_source(path: str | Path, port: int = 0, *, log_requests: bool = False) -> ThreadingHTTPServer:
    initialize_source(path)
    return _SourceServer(path, port, log_requests=log_requests)


@contextmanager
def running_source(path: str | Path):
    with serve_source(path) as server:
        thread = Thread(target=server.serve_forever, kwargs={'poll_interval': 0.02})
        thread.start()
        try:
            yield f'http://127.0.0.1:{server.server_port}'
        finally:
            server.shutdown()
            thread.join()


def request_source(base: str, method: str, path: str, payload: dict | None = None) -> tuple[int, dict]:
    data = None if payload is None else json.dumps(payload).encode('utf-8')
    request = Request(base + path, data=data, headers={'Content-Type': 'application/json'}, method=method)
    try:
        response = urlopen(request, timeout=5)
    except HTTPError as exc:
        response = exc
    with response:
        return response.getcode(), json.load(response)


def main() -> None:
    parser = argparse.ArgumentParser(description='Museum guide source station')
    parser.add_argument('--db', required=True)
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('init').add_argument('--samples', action='store_true')
    commands.add_parser('serve').add_argument('--port', type=int, default=8070)
    args = parser.parse_args()
    if args.command == 'init':
        initialize_source(args.db, samples=args.samples)
        return
    with serve_source(args.db, args.port, log_requests=True) as server:
        print(f'http://127.0.0.1:{server.server_port}', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == '__main__':
    main()
