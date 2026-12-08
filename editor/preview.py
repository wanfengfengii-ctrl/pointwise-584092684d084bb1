from dataclasses import asdict, dataclass

from editor.stops import ordered_references
from editor.validation import ProofResult
from media.audio import decode_pcm, encode_pcm, join_audio
from media.frames import SAMPLE_RATE, count_frames


@dataclass(frozen=True)
class PreviewEntry:
    position: str
    output_start: int
    output_end: int
    source: dict


@dataclass(frozen=True)
class Preview:
    frames: int
    pcm: bytes
    entries: tuple[PreviewEntry, ...]

    def document(self) -> dict:
        return {
            'frames': self.frames, 'sample_rate': SAMPLE_RATE, 'pcm': encode_pcm(self.pcm),
            'entries': [asdict(entry) for entry in self.entries],
        }


def render_preview(proof: ProofResult, choices: dict | None = None) -> Preview:
    if proof.issues:
        raise ValueError('only an accepted proof can be rendered')
    if choices is None:
        choices = {}
    if not isinstance(choices, dict) or choices.keys() - {stop.id for stop in proof.stops if stop.choices}:
        raise ValueError('preview choices must name stops that have alternatives')
    if any(value is None for value in choices.values()):
        raise ValueError('explicit preview choices must name an alternative')
    offset = 0
    parts = []
    entries = []
    for stop in proof.stops:
        for reference in ordered_references(stop, choices.get(stop.id)):
            item = proof.material[reference.position]
            pcm = decode_pcm(item['pcm'])
            end = offset + count_frames(pcm)
            entries.append(PreviewEntry(reference.position, offset, end, item['source']))
            parts.append(pcm)
            offset = end
    return Preview(offset, join_audio(parts), tuple(entries))
