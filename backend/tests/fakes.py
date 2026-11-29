"""Shared fakes for domain tests that run without a database."""


class FakeResult:
    def __init__(self, rows):
        self._rows = list(rows)

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def fetchall(self):
        return list(self._rows)


class FakeConn:
    """Routes SQL statements to canned rows by substring match."""

    def __init__(self):
        self.routes = []
        self.executed = []

    def when(self, fragment, rows):
        self.routes.append((fragment, rows))
        return self

    def execute(self, sql, params=None):
        self.executed.append((sql, params))
        for fragment, rows in reversed(self.routes):
            if fragment in sql:
                return FakeResult(rows)
        raise AssertionError(f"Unexpected SQL: {sql}")

    def ran(self, fragment):
        return any(fragment in sql for sql, _ in self.executed)
