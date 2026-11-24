from fastapi import HTTPException


def api_error(status_code: int, code: str, /, **params) -> HTTPException:
    """화면이 번역할 수 있게 코드와 값만 보내는 오류."""
    return HTTPException(status_code=status_code, detail={"code": code, "params": params})
