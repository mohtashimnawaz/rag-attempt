const conversation = document.querySelector("#conversation");
const statusMessage = document.querySelector("#status");

function addMessage(kind, text, sources = []) {
  const message = document.createElement("article");
  message.className = `message ${kind}`;
  message.textContent = text;
  if (sources.length) {
    const list = document.createElement("div");
    list.className = "sources";
    const heading = document.createElement("strong");
    heading.textContent = "Sources";
    list.append(heading);
    for (const source of sources) {
      const item = document.createElement("div");
      item.textContent = `[${source.id}] ${source.filename}${source.page ? ` · page ${source.page}` : ""}`;
      list.append(item);
    }
    message.append(list);
  }
  conversation.querySelector(".welcome")?.remove();
  conversation.append(message);
  conversation.scrollTop = conversation.scrollHeight;
}

async function responseData(response) {
  const data = await response.json();
  if (!response.ok) throw new Error(data.detail || "Request failed.");
  return data;
}

async function loadAccount() {
  const response = await fetch("/api/me");
  if (response.status === 401) {
    location.assign("/login");
    return;
  }
  const user = await responseData(response);
  document.querySelector("#identity").textContent = `${user.username} · ${user.role}`;
  if (user.role === "admin") {
    document.querySelector("#admin-panel").hidden = false;
    loadDocuments();
  }
}

async function loadDocuments() {
  try {
    const data = await responseData(await fetch("/api/documents"));
    const list = document.querySelector("#documents");
    list.replaceChildren();
    for (const document of data.documents) {
      const item = document.createElement("li");
      const name = document.createElement("span");
      name.textContent = document.filename;
      const deleteButton = document.createElement("button");
      deleteButton.type = "button";
      deleteButton.className = "delete-document";
      deleteButton.textContent = "Delete";
      deleteButton.addEventListener("click", () => deleteDocument(document.id, document.filename));
      item.append(name, deleteButton);
      list.append(item);
    }
    if (!data.documents.length) {
      const item = document.createElement("li");
      item.textContent = "No documents uploaded yet.";
      list.append(item);
    }
  } catch (error) {
    document.querySelector("#upload-status").textContent = error.message;
  }
}

async function deleteDocument(documentId, filename) {
  if (!window.confirm(`Delete "${filename}"?`)) return;
  const status = document.querySelector("#upload-status");
  status.textContent = "Deleting document…";
  status.classList.remove("error");
  try {
    await responseData(await fetch(`/api/documents/${documentId}`, {
      method: "DELETE",
    }));
    status.textContent = `${filename} deleted.`;
    await loadDocuments();
  } catch (error) {
    status.textContent = error.message;
    status.classList.add("error");
  }
}

document.querySelector("#question-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const input = document.querySelector("#question");
  const question = input.value.trim();
  if (!question) return;
  const button = event.currentTarget.querySelector("button");
  addMessage("user", question);
  input.value = "";
  button.disabled = true;
  statusMessage.textContent = "Searching your documents…";
  statusMessage.classList.remove("error");
  try {
    const data = await responseData(await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question }),
    }));
    addMessage("assistant", data.answer, data.sources);
    statusMessage.textContent = "";
  } catch (error) {
    statusMessage.textContent = error.message;
    statusMessage.classList.add("error");
  } finally {
    button.disabled = false;
  }
});

document.querySelector("#upload-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const button = form.querySelector("button");
  const status = document.querySelector("#upload-status");
  button.disabled = true;
  status.textContent = "Uploading and indexing…";
  status.classList.remove("error");
  try {
    const data = await responseData(await fetch("/api/documents", {
      method: "POST",
      body: new FormData(form),
    }));
    status.textContent = `${data.filename} uploaded.`;
    form.reset();
    await loadDocuments();
  } catch (error) {
    status.textContent = error.message;
    status.classList.add("error");
  } finally {
    button.disabled = false;
  }
});

loadAccount();
