import pytest

from indatapilot.executor import execute


@pytest.mark.parametrize("sql", [
    "SELECT load_extension('not-a-real-extension')",
    "SELECT readfile('/etc/passwd')",
    "SELECT writefile('/tmp/indatapilot-should-not-exist', 'x')",
])
def test_blocks_dangerous_sqlite_functions(ws, sql):
    result = execute(ws, sql)
    assert result.status == "error"
    assert result.error


def test_readonly_authorizer_allows_select_and_cte(ws):
    result = execute(ws, "WITH valueset AS (SELECT 2 AS n) SELECT n FROM valueset")
    assert result.status == "ok"
    assert result.data == [{"n": 2}]


def test_execute_rejects_invalid_limit(ws):
    result = execute(ws, "SELECT 1", limit=0)
    assert result.status == "rejected"
    assert "limit" in result.error.lower()
