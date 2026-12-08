class InvalidChoice(ValueError):
    pass


def resolve_choice(options: dict, selection: str) -> str:
    if not isinstance(selection, str) or selection not in options:
        allowed = ', '.join(sorted(options))
        raise InvalidChoice(f'option is unavailable at this stop. Allowed options are {allowed}')
    return selection
