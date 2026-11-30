# Role-Based RAG Knowledge Assistant

A small web app for asking questions about company or course files. It uses SQLite full-text search to retrieve relevant text, filters retrieval by the signed-in user's role, and asks an OpenAI model to answer with source markers such as `[S1]`. Uploaded text, Markdown, and PDF files are split into searchable chunks; PDF citations include page numbers.

## Requirements

- Python 3.11+
- An OpenAI API key for generated answers

## Run locally

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e '.[dev]'
cp .env.example .env
```

Set `OPENAI_API_KEY` and a long random `SESSION_SECRET` in your environment (or export the values from `.env`; the app does not load dotenv files). Then create an administrator and role-specific accounts:

```bash
rag-assistant create-user admin --role admin
rag-assistant create-user alice --role employee
rag-assistant create-user bob --role student
uvicorn rag_assistant.app:app --reload
```

The CLI prompts for each password and requires at least 12 characters. Visit <http://127.0.0.1:8000>, sign in as the admin, and upload documents. Enter the comma-separated user roles allowed to retrieve each document; role names are created with the CLI and may be organization- or course-specific. Administrators can retrieve all documents. Non-admin users can only retrieve documents explicitly assigned to their role.

Set `COOKIE_SECURE=true` when serving the app over HTTPS. Use a unique `SESSION_SECRET` in production. The default SQLite database is `./data/rag.sqlite3`; set `RAG_DB_PATH` to change it. Supported uploads are `.txt`, `.md`, and `.pdf`, up to 10 MB each.

Administrators can filter and paginate documents, edit document role assignments, download original uploads, create and manage users, reset passwords, and delete documents. Signed-in users can view their recent chat history and change their own password.

## Tests

```bash
pytest
```

## Access-control notes

Document access is checked in the server-side retrieval and listing queries, not in the browser. User passwords are salted and hashed with PBKDF2-HMAC-SHA256. The app does not expose source excerpts outside the caller's authorized search results. Deploy behind HTTPS and provision user accounts through a trusted operator.
