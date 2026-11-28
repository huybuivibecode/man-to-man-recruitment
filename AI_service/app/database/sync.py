from __future__ import annotations

from functools import wraps
from threading import RLock
from typing import Any, Callable, TypeVar, cast


DATABASE_IO_LOCK = RLock()
F = TypeVar("F", bound=Callable[..., Any])


def synchronized_database_io(function: F) -> F:
    """Serialize access to the shared synchronous Supabase client in the local UI."""
    @wraps(function)
    def wrapped(*args: Any, **kwargs: Any) -> Any:
        with DATABASE_IO_LOCK:
            return function(*args, **kwargs)

    return cast(F, wrapped)
