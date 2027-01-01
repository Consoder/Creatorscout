"use client";
import { useToast } from "@astryxdesign/core/Toast";
import { useCallback } from "react";
import useSWR, { type SWRConfiguration } from "swr";
import type { Meta, Role, User } from "./types";

export class ApiError extends Error { constructor(message: string, public status: number) { super(message); } }

function message(detail: unknown, status: number) {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) return detail.map((d) => `${String(d.loc?.at(-1) ?? "").replace(/_/g, " ")}: ${String(d.msg).replace("Value error, ", "")}`).join(". ");
  return status >= 500 ? "The server could not complete this. Check that the API is running" : `Request failed (${status})`;
}

export async function api<T = unknown>(path: string, method = "GET", body?: unknown): Promise<T> {
  const form = body instanceof FormData;
  const r = await fetch(`/api${path}`, { method, headers: body && !form ? { "Content-Type": "application/json" } : undefined, body: form ? body : body ? JSON.stringify(body) : undefined });
  const data = r.status === 204 ? null : await r.json().catch(() => null);
  if (!r.ok) {
    if (r.status === 401 && path !== "/auth/login") window.location.href = "/login";
    throw new ApiError(message(data?.detail, r.status), r.status);
  }
  return data as T;
}

export const useApi = <T,>(path: string | null, opts?: SWRConfiguration) => useSWR<T, ApiError>(path, (p: string) => api<T>(p), { keepPreviousData: true, errorRetryCount: 2, errorRetryInterval: 1500, shouldRetryOnError: (e: ApiError) => e.status >= 500, ...opts });
export const useMeta = () => useApi<Meta>("/meta", { revalidateOnFocus: false }).data;

const ORDER: Role[] = ["viewer", "member", "manager", "admin"];
export function useMe() {
  const { data, error } = useApi<User>("/auth/me");
  return { me: data, error, can: (r: Role) => !!data && ORDER.indexOf(data.role) >= ORDER.indexOf(r) };
}

/** Runs an action and says what happened. Resolves to undefined on failure. */
export function useAct() {
  const toast = useToast();
  return useCallback(async <T,>(fn: () => Promise<T>, done?: string | ((r: T) => string)): Promise<T | undefined> => {
    try {
      const r = await fn();
      if (done) toast({ body: typeof done === "string" ? done : done(r) });
      return r;
    } catch (e) { toast({ type: "error", body: e instanceof Error ? e.message : "Something went wrong" }); }
  }, [toast]);
}
