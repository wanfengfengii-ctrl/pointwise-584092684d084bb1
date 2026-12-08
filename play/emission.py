from dataclasses import dataclass

from media.audio import decode_pcm
from media.frames import count_frames


@dataclass(frozen=True)
class Emission:
    position: str
    frames: int
    pcm: str
    source: dict

    def document(self) -> dict:
        return {'position': self.position, 'frames': self.frames, 'pcm': self.pcm, 'source': self.source}


def make_emission(item: dict) -> Emission:
    pcm = decode_pcm(item['pcm'])
    frames, source = item['frames'], item['source']
    if type(frames) is not int or frames <= 0 or count_frames(pcm) != frames:
        raise ValueError(f'invalid frozen frame count at {item["position"]}')
    if not isinstance(source, dict):
        raise ValueError('invalid frozen source')
    if source.keys() == {'silence'}:
        if source['silence'] is not True or any(pcm):
            raise ValueError('frozen silence contains sound or has an invalid marker')
    else:
        if source.keys() != {'recording', 'start', 'end'}:
            raise ValueError('frozen source needs a recording and two endpoints')
        recording, start, end = source['recording'], source['start'], source['end']
        if not isinstance(recording, str) or not recording or type(start) is not int or type(end) is not int:
            raise ValueError('invalid frozen recording identity or endpoints')
        if start < 0 or end - start != frames:
            raise ValueError('frozen recording range disagrees with playback frames')
    return Emission(item['position'], frames, item['pcm'], source)
