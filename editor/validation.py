import sqlite3
from dataclasses import dataclass

from editor.continuations import check_continuations, iter_reachable_references
from editor.drafts import DraftRevision
from editor.stops import Reference, StopError, StopSpec, parse_stops
from media.audio import encode_pcm, make_silence
from media.eligibility import IneligibleRecording
from media.frames import FrameRangeError
from media.segments import read_segment, read_source


@dataclass(frozen=True)
class ProofIssue:
    position: str
    code: str
    message: str


@dataclass(frozen=True)
class ProofResult:
    stops: tuple[StopSpec, ...]
    material: dict[str, dict]
    issues: tuple[ProofIssue, ...]


def _materialize(db: sqlite3.Connection, ref: Reference) -> dict:
    fields = ref.selector.keys()
    if fields == {'segment'}:
        audio = read_segment(db, ref.selector['segment']).document()
    elif 'recording' in fields and fields <= {'recording', 'start', 'end'}:
        audio = read_source(db, ref.selector['recording'], ref.selector.get('start'), ref.selector.get('end')).document()
    elif fields == {'silence'}:
        frames = ref.selector['silence']
        audio = {'frames': frames, 'pcm': encode_pcm(make_silence(frames)), 'source': {'silence': True}}
    else:
        raise ValueError('part must specify exactly one audio or silence source')
    return {'position': ref.position, **audio}


def validate_draft(db: sqlite3.Connection, draft: DraftRevision) -> ProofResult:
    try:
        stops = parse_stops(draft.stops)
    except StopError as exc:
        return ProofResult((), {}, (ProofIssue(exc.position, 'INVALID_STOP', str(exc)),))
    issues = [ProofIssue(position, 'INVALID_CONTINUATION', message)
              for position, message in check_continuations(stops)]
    material = {}
    for ref in iter_reachable_references(stops):
        try:
            material[ref.position] = _materialize(db, ref)
        except FrameRangeError as exc:
            issues.append(ProofIssue(ref.position, exc.code, str(exc)))
        except IneligibleRecording as exc:
            issues.append(ProofIssue(ref.position, 'INELIGIBLE_RECORDING', str(exc)))
        except KeyError as exc:
            issues.append(ProofIssue(ref.position, 'UNKNOWN_MATERIAL', str(exc.args[0])))
        except ValueError as exc:
            issues.append(ProofIssue(ref.position, 'INVALID_MATERIAL', str(exc)))
    return ProofResult(stops, material if not issues else {}, tuple(issues))
