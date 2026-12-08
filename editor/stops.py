import re
from dataclasses import dataclass

CHOICES = ('short', 'long')
_LABEL = re.compile(r'[A-Za-z0-9][A-Za-z0-9_-]{0,63}')


class StopError(ValueError):
    def __init__(self, position: str, message: str):
        super().__init__(message)
        self.position = position


@dataclass(frozen=True)
class Reference:
    position: str
    part: str
    selector: dict


@dataclass(frozen=True)
class StopSpec:
    id: str
    opening: tuple[Reference, ...]
    choices: dict[str, tuple[Reference, ...]]
    resume: str | None
    body: tuple[Reference, ...]


def require_label(value: str, field: str) -> str:
    if not isinstance(value, str) or not _LABEL.fullmatch(value):
        raise ValueError(f'{field} must be a label of 1 to 64 letters, digits, underscores or hyphens')
    return value


def _references(raw: list, stop: str, block: str, seen: set[str]) -> tuple[Reference, ...]:
    position = f'{stop}.{block}'
    if not isinstance(raw, list):
        raise StopError(position, 'expected a list of parts')
    result = []
    for item in raw:
        if not isinstance(item, dict):
            raise StopError(position, 'part must be an object')
        try:
            part = require_label(item.get('id'), 'part id')
        except ValueError as exc:
            raise StopError(position, str(exc)) from exc
        occurrence = f'{stop}.{part}'
        if part in seen:
            raise StopError(occurrence, 'repeated part id in the same stop')
        seen.add(part)
        result.append(Reference(occurrence, part, {key: value for key, value in item.items() if key != 'id'}))
    return tuple(result)


def parse_stops(raw: list) -> tuple[StopSpec, ...]:
    if not isinstance(raw, list) or not raw:
        raise StopError('stops', 'a draft needs at least one ordered stop')
    stops = []
    for index, stop in enumerate(raw):
        position = f'stops[{index}]'
        if not isinstance(stop, dict) or stop.keys() - {'id', 'opening', 'choices', 'resume', 'body'}:
            raise StopError(position, 'invalid stop fields')
        try:
            stop_id = require_label(stop.get('id'), 'stop id')
        except ValueError as exc:
            raise StopError(position, str(exc)) from exc
        raw_choices = stop.get('choices', {})
        if not isinstance(raw_choices, dict):
            raise StopError(stop_id, 'choices must be an object containing ordered parts')
        seen: set[str] = set()
        opening = _references(stop.get('opening'), stop_id, 'opening', seen)
        if not opening:
            raise StopError(stop_id, 'the opening must contain at least one part')
        choices = {name: _references(parts, stop_id, name, seen) for name, parts in raw_choices.items()}
        body = _references(stop.get('body', []), stop_id, 'body', seen)
        stops.append(StopSpec(stop_id, opening, choices, stop.get('resume'), body))
    if len({stop.id for stop in stops}) != len(stops):
        raise StopError('stops', 'repeated stop id')
    return tuple(stops)


def ordered_references(stop: StopSpec, selected: str | None = None) -> tuple[Reference, ...]:
    if not stop.choices:
        if selected is not None:
            raise ValueError(f'{stop.id} has no choice')
        return stop.opening + stop.body
    selected = 'short' if selected is None else selected
    if not isinstance(selected, str) or selected not in stop.choices:
        raise ValueError(f'invalid preview choice at {stop.id}')
    return stop.opening + stop.choices[selected] + stop.body
