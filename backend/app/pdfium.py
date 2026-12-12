"""PDFium(pypdfium2)은 여러 스레드에서 동시에 쓰면 안 된다(멈추거나 꺼짐). 쓰는 곳은 모두 이 자물쇠를 잡는다."""

import functools
import threading

LOCK = threading.RLock()


def one_at_a_time(fn):
    """이 함수를 한 번에 하나만 돌린다."""

    @functools.wraps(fn)
    def run(*args, **kwargs):
        with LOCK:
            return fn(*args, **kwargs)

    return run
