from dataclasses import dataclass

FRAME_BYTES = 2
SAMPLE_RATE = 8000


class FrameRangeError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class FrameSpan:
    start: int
    end: int

    @property
    def frames(self) -> int:
        return self.end - self.start


def count_frames(pcm: bytes) -> int:
    if not isinstance(pcm, bytes) or len(pcm) % FRAME_BYTES:
        raise ValueError('PCM must contain whole 16-bit frames')
    return len(pcm) // FRAME_BYTES


def validate_span(start: int, end: int, available: int) -> FrameSpan:
    if type(start) is not int or type(end) is not int:
        raise FrameRangeError('INVALID_ENDPOINT', 'both frame endpoints must be integers')
    if start < 0 or end > available:
        raise FrameRangeError('OUT_OF_RANGE', f'range [{start},{end}) is outside [0,{available})')
    if start >= end:
        raise FrameRangeError('EMPTY_RANGE', f'range [{start},{end}) must have positive length')
    return FrameSpan(start, end)


def byte_bounds(span: FrameSpan) -> tuple[int, int]:
    return span.start * FRAME_BYTES, span.end * FRAME_BYTES
