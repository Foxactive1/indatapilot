from fastapi.testclient import TestClient
from indatapilot.web import create_app
from indatapilot.workspace import Workspace


def test_overview_lists_only_valid_workspaces(tmp_path):
    Workspace.create(tmp_path / "sales", name="sales")
    (tmp_path / "not-a-workspace").mkdir()
    client = TestClient(create_app(tmp_path))
    response = client.get("/api/overview")
    assert response.status_code == 200
    assert response.json()["workspaces"] == ["sales"]
    assert response.json()["active"] == "sales"


def test_query_endpoint_uses_readonly_executor(tmp_path):
    ws = Workspace.create(tmp_path / "sales", name="sales")
    ws.db.execute("CREATE TABLE orders (amount INTEGER)")
    ws.db.execute("INSERT INTO orders VALUES (10)")
    ws.db.commit()
    ws.close()
    client = TestClient(create_app(tmp_path))
    response = client.post("/api/query", json={
        "workspace": "sales", "sql": "SELECT SUM(amount) AS total FROM orders"
    })
    assert response.status_code == 200
    assert response.json()["data"] == [{"total": 10}]


def test_query_endpoint_rejects_write_sql(tmp_path):
    client = TestClient(create_app(tmp_path))
    Workspace.create(tmp_path / "sales", name="sales")
    response = client.post("/api/query", json={
        "workspace": "sales", "sql": "DROP TABLE orders"
    })
    assert response.status_code == 200
    assert response.json()["status"] == "rejected"


def test_workspace_path_traversal_is_rejected(tmp_path):
    client = TestClient(create_app(tmp_path))
    response = client.get("/api/overview?workspace=../outside")
    assert response.status_code == 400
