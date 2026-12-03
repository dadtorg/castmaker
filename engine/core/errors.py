from __future__ import annotations
from typing import Any
from fastapi import HTTPException

def _err(status: int, code: str, message: str, detail: Any=None) -> HTTPException:
    body: dict[str, Any] = {'code': code, 'message': message}
    if detail is not None:
        body['detail'] = detail
    return HTTPException(status_code=status, detail=body)

def not_found(what: str) -> HTTPException:
    return _err(404, 'not_found', f'{what} not found')

def invalid(message: str, detail: Any=None) -> HTTPException:
    return _err(422, 'invalid', message, detail)

def bad_request(message: str, detail: Any=None) -> HTTPException:
    return _err(400, 'bad_request', message, detail)

def conflict(message: str, server: Any=None) -> HTTPException:
    return _err(409, 'conflict', message, {'server': server})

def age_gate(message: str, card: Any=None) -> HTTPException:
    return _err(409, 'age_gate', message, {'card': card})
