export type JobStatus = "queued" | "running" | "completed" | "failed" | "cancelled" | "interrupted";
export type ProfileId = "fast" | "quality" | "detail";
export type Preservation = "off" | "standard" | "strong";

export interface Conversation {
  id: string;
  title: string;
  active_image_id: string | null;
  created_at: number;
  updated_at: number;
}

export interface Image {
  id: string;
  parent_id: string | null;
  job_id: string | null;
  kind: "original" | "generated" | "reference";
  original_name: string | null;
  format: string;
  width: number;
  height: number;
  bytes: number;
  created_at: number;
  deleted_at: number | null;
}

export interface Job {
  id: string;
  conversation_id: string;
  source_image_id: string;
  mask_id: string | null;
  reference_ids: string[] | null;
  prompt: string;
  preservation: Preservation;
  profile: ProfileId;
  settings: { steps: number; resolution: number };
  seed: number;
  status: JobStatus;
  position: number;
  stage: string | null;
  step: number | null;
  total_steps: number | null;
  cancel_requested: boolean;
  error: string | null;
  created_at: number;
  started_at: number | null;
  finished_at: number | null;
}

export interface ConversationDetail extends Conversation {
  images: Image[];
  jobs: Job[];
}

export interface Profile {
  id: ProfileId;
  label: string;
  steps: number;
  resolution: number;
  estimated_seconds: number;
}

export interface Host {
  now: number;
  state: "idle" | "starting" | "busy" | "waiting_for_memory" | "paused";
  problem: string | null;
  engine: string;
  queued: number;
  storage_bytes: number;
  memory: { available_gib: number; pressure: string };
  profiles: Profile[];
}

export interface Settings {
  default_profile: ProfileId;
  default_preservation: Preservation;
  idle_unload_minutes: number;
  min_available_gib: number;
}

export interface Device {
  id: string;
  name: string;
  created_at: number;
  last_seen_at: number;
}

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

function describe(status: number, body: string): string {
  try {
    const { detail } = JSON.parse(body);
    if (typeof detail === "string") return detail;
    if (detail?.[0]?.msg) return detail[0].msg;
  } catch {
    // Not JSON: fall through to the general message.
  }
  return `VEYRA could not do that (error ${status}).`;
}

const OFFLINE = "The Mac is not reachable. Check that VEYRA is running.";

export async function api<T = void>(method: string, path: string, body?: unknown): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/api${path}`, {
      method,
      headers: body === undefined ? undefined : { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(0, OFFLINE);
  }
  const text = await response.text();
  if (!response.ok) throw new ApiError(response.status, describe(response.status, text));
  return (text ? JSON.parse(text) : undefined) as T;
}

/** A key the host uses to recognise a repeated request. */
export function requestKey(): string {
  return Array.from(crypto.getRandomValues(new Uint8Array(16)), (b) =>
    b.toString(16).padStart(2, "0")).join("");
}

async function sha256(file: Blob): Promise<string | null> {
  if (!crypto.subtle) return null;
  const digest = await crypto.subtle.digest("SHA-256", await file.arrayBuffer());
  return Array.from(new Uint8Array(digest), (b) => b.toString(16).padStart(2, "0")).join("");
}

/** Upload with progress. A dropped connection is retried without adding the photo twice. */
export async function uploadImage(
  conversationId: string, file: File, onProgress: (fraction: number) => void,
  kind: "original" | "reference" = "original",
): Promise<Image> {
  const query = new URLSearchParams({ filename: file.name, key: requestKey(), kind });
  const hash = await sha256(file);
  if (hash) query.set("sha256", hash);
  const send = () => new Promise<Image>((resolve, reject) => {
    const request = new XMLHttpRequest();
    request.open("POST", `/api/conversations/${conversationId}/images?${query}`);
    request.upload.onprogress = (e) => e.lengthComputable && onProgress(e.loaded / e.total);
    request.onerror = () => reject(new ApiError(0, OFFLINE));
    request.onload = () => request.status < 300
      ? resolve(JSON.parse(request.responseText))
      : reject(new ApiError(request.status, describe(request.status, request.responseText)));
    request.send(file);
  });
  for (let attempt = 1; ; attempt++) {
    try {
      return await send();
    } catch (error) {
      if (!(error instanceof ApiError) || error.status !== 0 || attempt === 3) throw error;
      await new Promise((r) => setTimeout(r, attempt * 1000));
    }
  }
}

export async function uploadMask(
  conversationId: string, sourceId: string, mask: Blob,
): Promise<string> {
  const response = await fetch(
    `/api/conversations/${conversationId}/masks?source_image_id=${sourceId}`,
    { method: "POST", body: mask },
  ).catch(() => { throw new ApiError(0, OFFLINE); });
  const text = await response.text();
  if (!response.ok) throw new ApiError(response.status, describe(response.status, text));
  return JSON.parse(text).id;
}

export const fileUrl = (id: string) => `/api/images/${id}/file`;
export const thumbUrl = (id: string) => `/api/images/${id}/thumb`;
export const downloadUrl = (id: string) => `/api/images/${id}/file?download=true`;
