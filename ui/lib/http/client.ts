"use client";

export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string, public fields?: Record<string, string>) { super(message); }
}
/** Initialize CSRF protection for the current session before each mutation. */
async function csrf(): Promise<string> {
  const response = await fetch("/api/csrf", { cache: "no-store", credentials: "same-origin" });
  if (!response.ok) throw new ApiError(response.status, "csrf", "Unable to initialize form. Please retry.");
  return (await response.json()).token;
}
/** Same-origin typed JSON transport used exclusively by feature services. */
export async function requestJson<T>(path: string, options: RequestInit = {}): Promise<T> {
  if (!path.startsWith("/api/") || path.startsWith("//")) throw new Error("Invalid API path");
  const headers = new Headers(options.headers);
  if (options.body && !(options.body instanceof FormData)) headers.set("Content-Type", "application/json");
  if (options.method && !["GET", "HEAD"].includes(options.method)) headers.set("X-CSRF-Token", await csrf());
  const response = await fetch(path, { ...options, headers, credentials: "same-origin", cache: "no-store" });
  if (!response.ok) {
    const value = await response.json().catch(() => ({}));
    throw new ApiError(response.status, value.error?.code ?? "request_failed", value.error?.message ?? "Request failed. Please retry.", value.error?.fields);
  }
  return response.status === 204 ? undefined as T : response.json();
}
/** Upload one file with transfer progress; response still decides whether storage succeeded. */
export async function uploadFile<T>(path: string, file: File, onProgress: (percent: number) => void): Promise<T> {
  if (!path.startsWith("/api/")) throw new Error("Invalid API path");
  const protection = await csrf();
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest(); xhr.open("PUT", path); xhr.timeout = 600000;
    xhr.setRequestHeader("X-CSRF-Token", protection);
    xhr.upload.onprogress = (event) => { if (event.lengthComputable) onProgress(Math.round(event.loaded / event.total * 100)); };
    xhr.onerror = xhr.ontimeout = () => reject(new ApiError(503, "upload_interrupted", "Upload interrupted. Retry with the same image."));
    xhr.onload = () => {
      let value; try { value = JSON.parse(xhr.responseText); } catch { reject(new ApiError(503, "invalid_response", "Unable to confirm upload.")); return; }
      if (xhr.status >= 200 && xhr.status < 300) resolve(value);
      else reject(new ApiError(xhr.status, value.error?.code ?? "upload_failed", value.error?.message ?? "Upload failed.", value.error?.fields));
    };
    const form = new FormData(); form.append("file", file); xhr.send(form);
  });
}
