import { accessToken } from "./auth";

const API_BASE = (import.meta.env.PUBLIC_API_BASE_URL || "").replace(/\/$/, "");

export class ApiError extends Error {
  status: number;
  code: string;
  constructor(message: string, status: number, code = "api_error") {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
  }
}

export async function api<T>(path: string, options: RequestInit = {}, tenantId = ""): Promise<T> {
  if (!API_BASE) throw new Error("API is not configured. Set PUBLIC_API_BASE_URL at build time.");
  const token = await accessToken();
  const headers = new Headers(options.headers || {});
  headers.set("Authorization", "Bearer " + token);
  headers.set("Accept", "application/json");
  if (tenantId.trim()) headers.set("X-Tenant-Id", tenantId.trim());
  if (options.body && !(options.body instanceof Blob) && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
  const response = await fetch(API_BASE + path, { ...options, headers, cache: "no-store" });
  const raw = await response.text();
  let payload: any = {};
  try { payload = raw ? JSON.parse(raw) : {}; } catch { payload = { message: raw }; }
  if (!response.ok) {
    const rowErrors = Array.isArray(payload?.errors) ? payload.errors.map((item: any) => "Row " + item.row + " · " + item.field + ": " + item.message).join("; ") : "";
    const detail = payload?.error?.message || payload?.error || rowErrors || payload?.message || "The request could not be completed.";
    throw new ApiError(String(detail), response.status, String(payload?.error?.code || "api_error"));
  }
  return payload as T;
}

export function post<T>(path: string, body: unknown, tenantId = "") {
  return api<T>(path, { method: "POST", body: JSON.stringify(body) }, tenantId);
}

export function put<T>(path: string, body: unknown, tenantId = "") {
  return api<T>(path, { method: "PUT", body: JSON.stringify(body) }, tenantId);
}

export function apiBaseConfigured() { return Boolean(API_BASE); }
