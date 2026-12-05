from contextlib import contextmanager
from threading import Lock
from weakref import WeakValueDictionary


WEB_SESSION_PREFIX = "web-"
_turns = WeakValueDictionary()
_turns_guard = Lock()


class WebChatConflict(ValueError):
    pass


def is_web_chat(session_id: str | None) -> bool:
    return bool(session_id and session_id.startswith(WEB_SESSION_PREFIX))


@contextmanager
def web_chat_turn(session_id: str):
    with _turns_guard:
        lock = _turns.setdefault(session_id, Lock())
    if not lock.acquire(blocking=False):
        raise WebChatConflict("Hội thoại đang xử lý tin nhắn. Vui lòng thử lại sau khi có phản hồi.")
    try:
        yield
    finally:
        lock.release()
