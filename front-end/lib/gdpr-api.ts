import { cookieFetch } from "./auth-session";

export interface DataExport {
  id: string;
  status: "pending" | "ready" | "failed";
  size_bytes: number | null;
  created_at: string;
  expires_at: string;
  completed_at: string | null;
}

async function response(path: string, method = "GET", signal?: AbortSignal) {
  const result = await cookieFetch(`gdpr/${path}`, { method, signal });
  if (!result.ok || (result.status === 202 && path.endsWith("download/"))) {
    const messages: Record<number, string> = {
      202: "Your export is still being prepared.",
      401: "Please sign in again to access your exports.",
      404: "This export is no longer available.",
      409: "This export failed. Please request a new one.",
      410: "This export has expired. Please request a new one.",
      429: "Please wait before trying again.",
    };
    throw new Error(
      messages[result.status] ?? "The export service is unavailable. Please try again.",
    );
  }
  return result;
}
async function json<T>(path: string, method = "GET", signal?: AbortSignal): Promise<T> {
  const result = await response(path, method, signal);
  const payload = await result.json();
  if (payload.success === false) throw new Error(payload.message || "The export request failed.");
  return payload.data ?? payload;
}
const idPath = (id: string) => `${encodeURIComponent(id)}/`;
export const gdprApi = {
  async list(signal?: AbortSignal): Promise<DataExport[]> {
    const data = await json<DataExport[] | { results: DataExport[] }>("", "GET", signal);
    return Array.isArray(data) ? data : data.results;
  },
  create: () => json<DataExport>("", "POST"),
  status: (id: string, signal?: AbortSignal) => json<DataExport>(idPath(id), "GET", signal),
  email: (id: string) => json<{ detail: string; expires_in: number }>(`${idPath(id)}link/`, "POST"),
  revoke: (id: string) => response(`${idPath(id)}revoke/`, "DELETE"),
  async download(id: string) {
    const result = await response(`${idPath(id)}download/`);
    const url = URL.createObjectURL(await result.blob());
    const link = document.createElement("a");
    link.href = url;
    link.download = `cinebox-export-${id}.json.gz`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  },
};
