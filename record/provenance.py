from dataclasses import asdict, dataclass

from play.emission import make_emission
from release.bundles import FrozenBundle


class ProvenanceMismatch(ValueError):
    pass


@dataclass(frozen=True)
class ProvenanceEntry:
    seq: int
    position: str
    frames: int
    source: dict


def verify_provenance(bundle: FrozenBundle, emissions: list[dict]) -> tuple[ProvenanceEntry, ...]:
    items = {item['position']: item for item in bundle.iter_items()}
    seen: set[str] = set()
    entries = []
    for seq, emission in enumerate(emissions, 1):
        position = emission['position']
        if emission['seq'] != seq or position in seen or position not in items:
            raise ProvenanceMismatch(f'unknown, repeated, or misordered occurrence at emission {seq}')
        expected = make_emission(items[position]).document()
        if emission != {'seq': seq, **expected}:
            raise ProvenanceMismatch(f'frozen playback details differ at {position}')
        seen.add(position)
        entries.append(ProvenanceEntry(seq, position, emission['frames'], emission['source']))
    if not entries:
        raise ProvenanceMismatch('completed session has no emissions')
    return tuple(entries)


def build_provenance_list(bundle: FrozenBundle, emissions: list[dict]) -> list[dict]:
    return [asdict(entry) for entry in verify_provenance(bundle, emissions)]
