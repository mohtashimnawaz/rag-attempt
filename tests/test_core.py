import pytest

from rag_assistant import core


@pytest.fixture(autouse=True)
def isolated_database(tmp_path, monkeypatch):
    monkeypatch.setenv("RAG_DB_PATH", str(tmp_path / "assistant.sqlite3"))
    core.initialize_database()


def create_user(username: str, role: str) -> None:
    core.add_user(username, "correct horse battery staple", role)


def test_authenticates_users_and_rejects_wrong_password():
    create_user("alice", "employee")

    assert core.authenticate("alice", "correct horse battery staple") == "employee"
    assert core.authenticate("alice", "wrong password") is None
    assert core.authenticate("missing", "correct horse battery staple") is None


def test_search_returns_only_chunks_allowed_for_user_role():
    create_user("admin", "admin")
    create_user("alice", "employee")
    create_user("bob", "student")
    core.add_document(
        "employee-handbook.txt",
        "admin",
        ["employee"],
        [(None, "Employees receive an annual wellness allowance.")],
    )
    core.add_document(
        "student-guide.txt",
        "admin",
        ["student"],
        [(None, "Students receive a library access card.")],
    )

    employee_results = core.search_documents("wellness allowance", "employee")
    student_results = core.search_documents("wellness allowance", "student")
    admin_results = core.search_documents("library access", "admin")

    assert [result.filename for result in employee_results] == ["employee-handbook.txt"]
    assert student_results == []
    assert [result.filename for result in admin_results] == ["student-guide.txt"]


def test_chunking_handles_empty_text_and_bounds_chunk_size():
    assert core.chunk_text(" \n\t ") == []
    chunks = core.chunk_text("word " * 500, size=100, overlap=20)
    assert len(chunks) > 1
    assert all(len(chunk) <= 100 for chunk in chunks)


def test_document_upload_rejects_unknown_role():
    create_user("admin", "admin")

    with pytest.raises(ValueError, match="Unknown role"):
        core.add_document("private.txt", "admin", ["unknown"], [(None, "secret text")])


def test_document_upload_rejects_text_without_searchable_content():
    create_user("admin", "admin")

    with pytest.raises(ValueError, match="no searchable text"):
        core.add_document("empty.txt", "admin", ["admin"], [(None, " \n\t ")])


def test_delete_document_removes_document_and_search_index():
    create_user("admin", "admin")
    document_id = core.add_document(
        "retired.txt",
        "admin",
        ["admin"],
        [(None, "This searchable text belongs to a retired document.")],
    )

    assert core.delete_document(document_id) is True
    assert core.delete_document(document_id) is False
    assert core.list_documents("admin") == []
    assert core.search_documents("retired document", "admin") == []
