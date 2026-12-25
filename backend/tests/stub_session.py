"""Phiên DB giả cho test luật nghiệp vụ không cần Postgres (``pytest --noconftest``)."""


class StubSession:
    """``scalar`` trả lần lượt các giá trị đã cho; đếm commit / rollback, giữ dòng đã ``add``."""

    def __init__(self, *scalars) -> None:
        self.scalars_left = list(scalars)
        self.added: list = []
        self.commits = 0
        self.rollbacks = 0

    async def scalar(self, _query):
        return self.scalars_left.pop(0) if self.scalars_left else None

    def add(self, row) -> None:
        self.added.append(row)

    async def execute(self, _statement) -> None: ...

    async def refresh(self, _row, **_options) -> None: ...

    async def flush(self) -> None: ...

    async def commit(self) -> None:
        self.commits += 1

    async def rollback(self) -> None:
        self.rollbacks += 1
