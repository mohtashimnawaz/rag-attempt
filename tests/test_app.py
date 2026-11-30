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
