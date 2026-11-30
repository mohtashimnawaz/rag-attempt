from fastapi.testclient import TestClient

from rag_assistant import core
from rag_assistant.app import app


def test_chat_cites_only_documents_visible_to_signed_in_role(tmp_path, monkeypatch):
    monkeypatch.setenv("RAG_DB_PATH", str(tmp_path / "assistant.sqlite3"))
    monkeypatch.setenv("SESSION_SECRET", "test-session-secret")
    core.initialize_database()
    core.add_user("admin", "correct horse battery staple", "admin")
    core.add_user("employee", "correct horse battery staple", "employee")
    core.add_user("student", "correct horse battery staple", "student")
    core.add_document(
        "employee-policy.txt",
        "admin",
        ["employee"],
        [(None, "Employees can request flexible working hours.")],
    )
    core.add_document(
        "student-policy.txt",
        "admin",
        ["student"],
        [(None, "Students can request library study rooms.")],
    )

    async def fake_answer(question, sources):
        assert question == "What flexible working options are available?"
        assert [source["filename"] for source in sources] == ["employee-policy.txt"]
        return "Employees can request flexible working hours [S1]."

    monkeypatch.setattr("rag_assistant.app.generate_answer", fake_answer)
    with TestClient(app) as client:
        login = client.post(
            "/login",
            data={"username": "employee", "password": "correct horse battery staple"},
            follow_redirects=False,
        )
        assert login.status_code == 303
        response = client.post(
            "/api/chat", json={"question": "What flexible working options are available?"}
        )

    assert response.status_code == 200
    assert response.json()["answer"].endswith("[S1].")
    assert [source["filename"] for source in response.json()["sources"]] == [
        "employee-policy.txt"
    ]


def test_admin_can_delete_document_but_employee_cannot(tmp_path, monkeypatch):
    monkeypatch.setenv("RAG_DB_PATH", str(tmp_path / "assistant.sqlite3"))
    monkeypatch.setenv("SESSION_SECRET", "test-session-secret")
    core.initialize_database()
    core.add_user("admin", "correct horse battery staple", "admin")
    core.add_user("employee", "correct horse battery staple", "employee")
    document_id = core.add_document(
        "employee-policy.txt",
        "admin",
        ["employee"],
        [(None, "Employees can request flexible working hours.")],
    )

    with TestClient(app) as client:
        employee_login = client.post(
            "/login",
            data={"username": "employee", "password": "correct horse battery staple"},
            follow_redirects=False,
        )
        assert employee_login.status_code == 303
        forbidden = client.delete(f"/api/documents/{document_id}")
        assert forbidden.status_code == 403

        admin_login = client.post(
            "/login",
            data={"username": "admin", "password": "correct horse battery staple"},
            follow_redirects=False,
        )
        assert admin_login.status_code == 303
        deleted = client.delete(f"/api/documents/{document_id}")
        missing = client.delete(f"/api/documents/{document_id}")

    assert deleted.status_code == 200
    assert deleted.json() == {"id": document_id}
    assert missing.status_code == 404


def test_admin_features_role_users_password_history_and_download(tmp_path, monkeypatch):
    monkeypatch.setenv("RAG_DB_PATH", str(tmp_path / "assistant.sqlite3"))
    monkeypatch.setenv("SESSION_SECRET", "test-session-secret")
    core.initialize_database()
    core.add_user("admin", "correct horse battery staple", "admin")
    core.add_user("employee", "correct horse battery staple", "employee")
    document_id = core.add_document(
        "employee.txt",
        "admin",
        ["employee"],
        [(None, "Employee download content.")],
        content_type="text/plain",
        original_data=b"Employee download content.",
    )
    async def fake_answer(question, sources):
        return "Employee download content [S1]."
    monkeypatch.setattr("rag_assistant.app.generate_answer", fake_answer)

    with TestClient(app) as client:
        login = client.post(
            "/login",
            data={"username": "admin", "password": "correct horse battery staple"},
            follow_redirects=False,
        )
        assert login.status_code == 303

        listed = client.get("/api/documents?search=employee&limit=10&offset=0")
        assert listed.status_code == 200
        assert listed.json()["total"] == 1
        assert listed.json()["documents"][0]["id"] == document_id

        roles = client.patch(
            f"/api/documents/{document_id}/roles",
            json={"roles": ["student"]},
        )
        assert roles.status_code == 400

        users = client.post(
            "/api/users",
            json={
                "username": "student1",
                "password": "correct horse battery staple",
                "role": "student",
            },
        )
        assert users.status_code == 200

        roles = client.patch(
            f"/api/documents/{document_id}/roles",
            json={"roles": ["student"]},
        )
        assert roles.status_code == 200

        download = client.get(f"/api/documents/{document_id}/download")
        assert download.status_code == 200
        assert download.content == b"Employee download content."

        chat = client.post("/api/chat", json={"question": "download content"})
        assert chat.status_code == 200
        history = client.get("/api/chat/history")
        assert history.status_code == 200
        assert history.json()["messages"][0]["question"] == "download content"

        password = client.post(
            "/api/account/password",
            json={
                "current_password": "correct horse battery staple",
                "new_password": "a different secure password",
            },
        )
        assert password.status_code == 200
