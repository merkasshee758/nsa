// Calls to the back end. Errors come back as plain sentences, which the pages show as they are.

// reasons: the plain reasons a change or export was refused (empty when there are none).
export class ApiError extends Error {
  reasons: string[] = [];
}

async function call<T>(method: string, url: string, body?: unknown): Promise<T> {
  const response = await fetch(url, {
    method,
    headers: body === undefined ? {} : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const data: unknown = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = (data as { detail?: unknown }).detail;
    if (detail && typeof detail === "object") {
      const { message, reasons } = detail as { message?: string; reasons?: string[] };
      const error = new ApiError(message ?? `Something went wrong (${response.status}).`);
      error.reasons = reasons ?? [];
      throw error;
    }
    throw new ApiError(typeof detail === "string" ? detail : `Something went wrong (${response.status}).`);
  }
  return data as T;
}

export const api = {
  get: <T,>(url: string) => call<T>("GET", url),
  send: <T,>(method: string, url: string, body?: unknown) => call<T>(method, url, body),
};

export async function uploadScrape(file: File): Promise<{ import_id: number; state: string }> {
  const form = new FormData();
  form.append("file", file);
  const response = await fetch("/api/imports/upload", { method: "POST", body: form });
  const data: unknown = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = (data as { detail?: unknown }).detail;
    throw new ApiError(typeof detail === "string" ? detail : "The file could not be uploaded.");
  }
  return data as { import_id: number; state: string };
}

export async function dropOnListing(listingId: number, files: File[], text: string): Promise<any> {
  const form = new FormData();
  for (const f of files) form.append("files", f);
  form.append("text", text);
  const response = await fetch(`/api/listings/${listingId}/drop`, { method: "POST", body: form });
  const data: unknown = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = (data as { detail?: unknown }).detail;
    throw new ApiError(typeof detail === "string" ? detail : "The drop could not be read.");
  }
  return data;
}
