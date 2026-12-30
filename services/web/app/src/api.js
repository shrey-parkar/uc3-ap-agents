// Every call goes to /api/… on this same site; nginx passes it to ap-api.
// The sign-in token lives in sessionStorage: it is gone when the tab closes.
const TOKEN_KEY = "uc3.token";

export const tokenStore = {
  get: () => sessionStorage.getItem(TOKEN_KEY),
  set: (t) => sessionStorage.setItem(TOKEN_KEY, t),
  clear: () => sessionStorage.removeItem(TOKEN_KEY),
};

export class ApiError extends Error {
  constructor(status, message) {
    super(message);
    this.status = status;
  }
}

let onUnauthorized = () => {};
export const setUnauthorizedHandler = (fn) => { onUnauthorized = fn; };

export async function api(path, { method = "GET", json, form, signal } = {}) {
  const headers = {};
  const token = tokenStore.get();
  if (token) headers.Authorization = `Bearer ${token}`;
  let body;
  if (json !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(json);
  } else if (form) {
    body = form; // the browser sets the multipart boundary
  }
  let res;
  try {
    res = await fetch(`/api${path}`, { method, headers, body, signal });
  } catch (e) {
    if (e.name === "AbortError") throw e;
    throw new ApiError(0, "Cannot reach the server. Check the connection and try again.");
  }
  let data = null;
  const text = await res.text();
  try { data = text ? JSON.parse(text) : null; } catch { data = null; }
  if (!res.ok) {
    if (res.status === 401 && path !== "/auth/login") onUnauthorized();
    const detail = data && typeof data.detail === "string" ? data.detail
      : res.status === 413 ? "Too much data in one request."
      : `Something went wrong (${res.status}).`;
    throw new ApiError(res.status, detail);
  }
  return data;
}

// A protected file (document image, approval pack, bank file) as a Blob, with the sign-in header.
export async function apiBlob(path) {
  const headers = {};
  const token = tokenStore.get();
  if (token) headers.Authorization = `Bearer ${token}`;
  let res;
  try {
    res = await fetch(`/api${path}`, { headers });
  } catch {
    throw new ApiError(0, "Cannot reach the server. Check the connection and try again.");
  }
  if (!res.ok) {
    if (res.status === 401) onUnauthorized();
    let detail = `Something went wrong (${res.status}).`;
    try { const d = await res.json(); if (typeof d.detail === "string") detail = d.detail; } catch { /* not JSON */ }
    throw new ApiError(res.status, detail);
  }
  const name = /filename="([^"]+)"/.exec(res.headers.get("Content-Disposition") || "")?.[1] || "download";
  return { blob: await res.blob(), name, sha256: res.headers.get("X-Bank-File-SHA256") };
}

// Save a Blob with the browser's normal download.
export function saveBlob({ blob, name }) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10000);
}
