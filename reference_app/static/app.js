"use strict";
let token = null; // kept in memory only
const $ = (id) => document.getElementById(id);

function show(signedIn, message = "") {
  $("login").hidden = signedIn;
  $("chat").hidden = !signedIn;
  $("message").textContent = message;
  if (!signedIn) { token = null; $("ask").reset(); $("answer").textContent = $("sources").textContent = ""; }
}

async function post(path, body) {
  const headers = { "Content-Type": "application/json" };
  if (token) headers.Authorization = `Bearer ${token}`;
  return fetch(path, { method: "POST", headers, body: body && JSON.stringify(body) });
}

async function submit(event, action) {
  event.preventDefault();
  $("message").textContent = "";
  try {
    await action(Object.fromEntries(new FormData(event.target)));
  } catch {
    $("message").textContent = "The service is unavailable. Try again.";
  }
}

$("login").addEventListener("submit", (e) => submit(e, async (data) => {
  const response = await post("/api/login", data);
  if (!response.ok) return show(false, "Sign-in failed. Check your details.");
  token = (await response.json()).token;
  $("login").reset();
  show(true);
}));

$("ask").addEventListener("submit", (e) => submit(e, async (data) => {
  $("answer").textContent = $("sources").textContent = "";
  const session = token;
  const response = await post("/api/ask", data);
  if (token !== session) return; // signed out meanwhile: never show this reply
  if (response.status === 401) return show(false, "Your session ended. Sign in again.");
  if (!response.ok) { $("message").textContent = "Your question could not be processed."; return; }
  const result = await response.json();
  if (token !== session) return;
  $("answer").textContent = result.answer;
  $("sources").textContent = result.citations.length ? `Source: ${result.citations.join(", ")}` : "";
}));

$("logout").addEventListener("click", async () => {
  try { await post("/api/logout"); } finally { show(false); }
});
