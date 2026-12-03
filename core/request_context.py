from contextvars import ContextVar, Token

_request_id_var: ContextVar[str] = ContextVar("request_id", default="-")
_user_id_var: ContextVar[str] = ContextVar("user_id", default="-")


def get_request_id() -> str:
    return _request_id_var.get()


def get_request_user_id() -> str:
    return _user_id_var.get()


def set_request_context(
    request_id: str | None = None,
    user_id: str | None = None,
) -> tuple[Token | None, Token | None]:
    req_tok = _request_id_var.set(request_id) if request_id is not None else None
    user_tok = _user_id_var.set(user_id) if user_id is not None else None
    return req_tok, user_tok


def set_request_user_id(user_id: str) -> Token:
    return _user_id_var.set(user_id)


def reset_request_context(tokens: tuple[Token | None, Token | None]) -> None:
    req_tok, user_tok = tokens
    if req_tok is not None:
        _request_id_var.reset(req_tok)
    if user_tok is not None:
        _user_id_var.reset(user_tok)
