const conversation = document.querySelector("#conversation");
const statusMessage = document.querySelector("#status");
const documentPageSize = 10;
let documentOffset = 0;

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
    loadUsers();
  }
  loadChatHistory();
  document.querySelector("#account-panel").hidden = false;
}

async function loadDocuments() {
  try {
    const filter = document.querySelector("#document-filter").value.trim();
    const data = await responseData(await fetch(
      `/api/documents?search=${encodeURIComponent(filter)}&limit=${documentPageSize}&offset=${documentOffset}`
    ));
    const list = document.querySelector("#documents");
    list.replaceChildren();
    for (const document of data.documents) {
      const item = document.createElement("li");
      const name = document.createElement("span");
      name.textContent = document.filename;
      const downloadLink = document.createElement("a");
      downloadLink.href = `/api/documents/${document.id}/download`;
      downloadLink.textContent = "Download";
      downloadLink.className = "download-document";
      const roleInput = document.createElement("input");
      roleInput.value = document.roles.join(", ");
      roleInput.className = "document-roles";
      roleInput.setAttribute("aria-label", `Allowed roles for ${document.filename}`);
      roleInput.addEventListener("change", () => updateDocumentRoles(document.id, roleInput.value));
      const deleteButton = document.createElement("button");
      deleteButton.type = "button";
      deleteButton.className = "delete-document";
      deleteButton.textContent = "Delete";
      deleteButton.addEventListener("click", () => deleteDocument(document.id, document.filename));
      item.append(name, roleInput, downloadLink, deleteButton);
      list.append(item);
    }
    if (!data.documents.length) {
      const item = document.createElement("li");
      item.textContent = "No documents uploaded yet.";
      list.append(item);
    }
    const page = Math.floor(documentOffset / documentPageSize) + 1;
    document.querySelector("#documents-page").textContent =
      `Page ${page} · ${data.total} document${data.total === 1 ? "" : "s"}`;
    document.querySelector("#documents-prev").disabled = documentOffset === 0;
    document.querySelector("#documents-next").disabled =
      documentOffset + documentPageSize >= data.total;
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

async function updateDocumentRoles(documentId, roles) {
  const status = document.querySelector("#upload-status");
  try {
    await responseData(await fetch(`/api/documents/${documentId}/roles`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        roles: roles.split(",").map((role) => role.trim()).filter(Boolean),
      }),
    }));
    status.textContent = "Document roles updated.";
    status.classList.remove("error");
  } catch (error) {
    status.textContent = error.message;
    status.classList.add("error");
  }
}

async function loadUsers() {
  try {
    const data = await responseData(await fetch("/api/users"));
    const list = document.querySelector("#users");
    list.replaceChildren();
    for (const user of data.users) {
      const item = document.createElement("li");
      const roleInput = document.createElement("input");
      roleInput.value = user.role;
      roleInput.setAttribute("aria-label", `Role for ${user.username}`);
      roleInput.addEventListener("change", () => updateUserRole(user.username, roleInput.value));
      const resetButton = document.createElement("button");
      resetButton.type = "button";
      resetButton.textContent = "Reset password";
      resetButton.addEventListener("click", () => resetUserPassword(user.username));
      const deleteButton = document.createElement("button");
      deleteButton.type = "button";
      deleteButton.textContent = "Delete";
      deleteButton.addEventListener("click", () => deleteUser(user.username));
      const name = document.createElement("strong");
      name.textContent = user.username;
      item.append(name, roleInput, resetButton, deleteButton);
      list.append(item);
    }
  } catch (error) {
    document.querySelector("#user-status").textContent = error.message;
  }
}

async function updateUserRole(username, role) {
  const status = document.querySelector("#user-status");
  try {
    await responseData(await fetch(`/api/users/${encodeURIComponent(username)}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ role }),
    }));
    status.textContent = `${username} role updated.`;
    await loadUsers();
  } catch (error) {
    status.textContent = error.message;
  }
}

async function resetUserPassword(username) {
  const password = window.prompt(`Enter a new password (at least 12 characters) for ${username}:`);
  if (!password) return;
  try {
    await responseData(await fetch(`/api/users/${encodeURIComponent(username)}/password`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ new_password: password }),
    }));
    document.querySelector("#user-status").textContent = `${username} password reset.`;
  } catch (error) {
    document.querySelector("#user-status").textContent = error.message;
  }
}

async function deleteUser(username) {
  if (!window.confirm(`Delete user "${username}"?`)) return;
  try {
    await responseData(await fetch(`/api/users/${encodeURIComponent(username)}`, {
      method: "DELETE",
    }));
    await loadUsers();
  } catch (error) {
    document.querySelector("#user-status").textContent = error.message;
  }
}

async function loadChatHistory() {
  try {
    const data = await responseData(await fetch("/api/chat/history?limit=20"));
    const list = document.querySelector("#chat-history");
    list.replaceChildren();
    for (const message of data.messages) {
      const item = document.createElement("li");
      const question = document.createElement("strong");
      question.textContent = message.question;
      const answer = document.createElement("span");
      answer.textContent = message.answer;
      item.append(question, answer);
      list.append(item);
    }
    if (!data.messages.length) {
      const item = document.createElement("li");
      item.textContent = "No previous questions.";
      list.append(item);
    }
  } catch (error) {
    statusMessage.textContent = error.message;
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
    await loadChatHistory();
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

document.querySelector("#document-filter").addEventListener("input", () => {
  documentOffset = 0;
  loadDocuments();
});

document.querySelector("#documents-prev").addEventListener("click", () => {
  documentOffset = Math.max(0, documentOffset - documentPageSize);
  loadDocuments();
});

document.querySelector("#documents-next").addEventListener("click", () => {
  documentOffset += documentPageSize;
  loadDocuments();
});

document.querySelector("#create-user-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  try {
    await responseData(await fetch("/api/users", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(Object.fromEntries(new FormData(form))),
    }));
    document.querySelector("#user-status").textContent = "User created.";
    form.reset();
    await loadUsers();
  } catch (error) {
    document.querySelector("#user-status").textContent = error.message;
  }
});

document.querySelector("#password-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  try {
    await responseData(await fetch("/api/account/password", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(Object.fromEntries(new FormData(form))),
    }));
    document.querySelector("#password-status").textContent = "Password changed.";
    form.reset();
  } catch (error) {
    document.querySelector("#password-status").textContent = error.message;
  }
});

loadAccount();
