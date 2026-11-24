from app.jobs.runner import JobError

LEVELS = ("error", "warning", "info")


class Issues:
    """검증 중 나온 문제 목록. 화면이 code 로 번역한다."""

    def __init__(self) -> None:
        self.items: list[dict] = []

    def add(self, level: str, code: str, **params) -> None:
        """문제 하나 추가."""
        if level not in LEVELS:
            raise ValueError(level)
        self.items.append({"level": level, "code": code, "params": params})

    def warning(self, code: str, **params) -> None:
        """경고."""
        self.add("warning", code, **params)

    def info(self, code: str, **params) -> None:
        """참고."""
        self.add("info", code, **params)


class DataError(JobError):
    """데이터를 더 처리할 수 없는 오류."""
