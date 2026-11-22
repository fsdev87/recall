from fastapi import HTTPException

NOT_BUILT = {501: {"description": "Not built yet"}}


def not_built(phase: str) -> HTTPException:
    return HTTPException(501, f"Not built yet (planned for SPEC phase {phase})")
