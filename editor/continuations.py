from collections.abc import Iterator

from editor.stops import CHOICES, Reference, StopSpec


def check_continuations(stops: tuple[StopSpec, ...]) -> list[tuple[str, str]]:
    issues = []
    for stop in stops:
        if not stop.choices:
            if stop.resume is not None:
                issues.append((stop.id, 'a linear stop has no branch return'))
            continue
        if set(stop.choices) != set(CHOICES) or any(not parts for parts in stop.choices.values()):
            issues.append((stop.id, 'the stop requires nonempty short and long alternatives'))
        if not stop.body or stop.resume != stop.body[0].part:
            issues.append((stop.id, 'branches must return to the first part of this stop body'))
    return issues


def iter_reachable_references(stops: tuple[StopSpec, ...]) -> Iterator[Reference]:
    for stop in stops:
        yield from stop.opening
        for choice in CHOICES:
            yield from stop.choices.get(choice, ())
        yield from stop.body
