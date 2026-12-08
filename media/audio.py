import base64
import binascii
from collections.abc import Iterable

from media.frames import FRAME_BYTES, FrameSpan, byte_bounds, count_frames, validate_span


def slice_audio(pcm: bytes, span: FrameSpan) -> bytes:
    checked = validate_span(span.start, span.end, count_frames(pcm))
    start, end = byte_bounds(checked)
    return pcm[start:end]


def make_silence(frames: int) -> bytes:
    if type(frames) is not int or frames <= 0:
        raise ValueError('silence must occupy a positive integer number of frames')
    return bytes(frames * FRAME_BYTES)


def join_audio(parts: Iterable[bytes]) -> bytes:
    return b''.join(parts)


def encode_pcm(pcm: bytes) -> str:
    return base64.b64encode(pcm).decode('ascii')


def decode_pcm(value: str) -> bytes:
    if not isinstance(value, str):
        raise ValueError('pcm must be Base64 text')
    try:
        pcm = base64.b64decode(value, validate=True)
    except (ValueError, binascii.Error) as exc:
        raise ValueError('invalid Base64 PCM') from exc
    count_frames(pcm)
    return pcm
