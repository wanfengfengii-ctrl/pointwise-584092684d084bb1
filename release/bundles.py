import json
from collections.abc import Iterator
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from release.snapshot import ApprovedSnapshot


@dataclass(frozen=True)
class FrozenBundle:
    version: int
    release_id: str
    guide: str
    revision: str
    approval: str | None
    linear: tuple[dict, ...]
    stops: tuple[dict, ...]

    def iter_items(self) -> Iterator[dict]:
        if self.version == 1:
            yield from self.linear
        else:
            for stop in self.stops:
                yield from stop['opening']
                for parts in stop['choices'].values():
                    yield from parts
                yield from stop['body']


def build_bundle(snapshot: 'ApprovedSnapshot', release_id: str) -> FrozenBundle:
    def freeze(references):
        return [snapshot.material[ref.position] for ref in references]

    stops = [
        {'id': stop.id, 'opening': freeze(stop.opening),
         'choices': {name: freeze(parts) for name, parts in stop.choices.items()},
         'body': freeze(stop.body)}
        for stop in snapshot.stops
    ]
    approval = snapshot.approval
    bundle = FrozenBundle(2, release_id, approval.guide, approval.revision, approval.id, (), tuple(stops))
    return decode_bundle(encode_bundle(bundle))


def encode_bundle(bundle: FrozenBundle) -> str:
    data = {'version': bundle.version, 'release_id': bundle.release_id,
            'guide': bundle.guide, 'revision': bundle.revision}
    if bundle.version == 1:
        data['items'] = bundle.linear
    else:
        data['stops'] = bundle.stops
        data['approval'] = bundle.approval
    return json.dumps(data, sort_keys=True, separators=(',', ':'), allow_nan=False)


def _check_items(items: list, seen: set[str], *, stop: str | None = None, required: bool = True) -> None:
    if not isinstance(items, list) or (required and not items):
        raise ValueError('bundle has a missing or empty playback block')
    for item in items:
        if not isinstance(item, dict) or item.keys() != {'position', 'frames', 'pcm', 'source'}:
            raise ValueError('bundle has an invalid playback item')
        position = item['position']
        if not isinstance(position, str) or not position or position in seen:
            raise ValueError('bundle has an empty or repeated occurrence')
        if stop is not None and (not position.startswith(f'{stop}.') or not position[len(stop) + 1:]):
            raise ValueError(f'bundle occurrence {position} does not belong to {stop}')
        seen.add(position)


def _check_stops(stops: list) -> None:
    if not isinstance(stops, list) or not stops:
        raise ValueError('bundle has no stops')
    stop_ids: set[str] = set()
    positions: set[str] = set()
    for stop in stops:
        if not isinstance(stop, dict) or stop.keys() != {'id', 'opening', 'choices', 'body'}:
            raise ValueError('invalid bundle stop')
        stop_id, choices = stop['id'], stop['choices']
        if not isinstance(stop_id, str) or not stop_id or '.' in stop_id or stop_id in stop_ids:
            raise ValueError('bundle contains an invalid or repeated stop id')
        if not isinstance(choices, dict) or (choices and choices.keys() != {'short', 'long'}):
            raise ValueError('bundle alternatives must be short and long')
        stop_ids.add(stop_id)
        _check_items(stop['opening'], positions, stop=stop_id)
        for parts in choices.values():
            _check_items(parts, positions, stop=stop_id)
        _check_items(stop['body'], positions, stop=stop_id, required=bool(choices))


def decode_bundle(encoded: str) -> FrozenBundle:
    data = json.loads(encoded)
    if not isinstance(data, dict) or type(data.get('version')) is not int:
        raise ValueError('invalid bundle envelope')
    fields = {'version', 'release_id', 'guide', 'revision'}
    for name in ('release_id', 'guide', 'revision'):
        if not isinstance(data.get(name), str) or not data[name]:
            raise ValueError(f'bundle requires {name}')
    release_id, guide, revision = data['release_id'], data['guide'], data['revision']
    if data['version'] == 1 and data.keys() == fields | {'items'}:
        _check_items(data['items'], set())
        return FrozenBundle(1, release_id, guide, revision, None, tuple(data['items']), ())
    if data['version'] == 2 and data.keys() == fields | {'stops', 'approval'}:
        if not isinstance(data['approval'], str) or not data['approval']:
            raise ValueError('bundle is missing its approval')
        _check_stops(data['stops'])
        return FrozenBundle(2, release_id, guide, revision, data['approval'], (), tuple(data['stops']))
    raise ValueError('unsupported bundle format')
