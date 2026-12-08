from media.catalog import Recording


class IneligibleRecording(ValueError):
    pass


def require_usable_recording(recording: Recording) -> Recording:
    if not recording.usable:
        raise IneligibleRecording(f'recording {recording.id} is unavailable for guide use')
    return recording
