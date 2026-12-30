export type Status =
  | "investigating"
  | "awaiting_approval"
  | "opening"
  | "opened"
  | "rejected"
  | "closed"
  | "failed";

export interface Listed {
  id: string;
  alert: { title: string; service: string; fired_at: string };
  status: Status;
  created_at: string;
  recording: string | null;
  component: string | null; // of the cause, once there is a report
  fault_type: string | null;
}

export interface Sources {
  live: boolean;
  recordings: { id: string; title: string; service: string; fired_at: string }[];
}

export interface Report {
  summary: string;
  component: string;
  fault_type: string;
  other_faults: { component: string; fault_type: string }[];
  started_at: string | null;
  evidence: { evidence_id: string; claim: string }[];
  suspect_deploy_id: string | null;
  action: string;
  action_detail: string;
  ruled_out: string[];
  not_checked: string[];
}

export interface Incident extends Omit<Listed, "component" | "fault_type"> {
  created_by: string;
  report: Report | null;
  evidence: Record<string, string> | null;
  usage: { seconds: number; tool_calls: number; cost: number; model: string } | null;
  change: {
    repository: string;
    base: string;
    branch: string;
    title: string;
    body: string;
    diff: string;
    digest: string;
  } | null;
  note: string | null;
  pull_request_url: string | null;
  decision: { approved: boolean; user_name: string; at: string; digest: string } | null;
}

export interface Step {
  id: number;
  at: string;
  kind: "started" | "tool" | "report" | "attempt" | "status" | "decision" | "retry";
  by?: string;
  tool?: string;
  arguments?: Record<string, string>;
  failed?: boolean;
  status?: Status;
  note?: string | null;
  approved?: boolean;
}

export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
  }
}

export async function api<T>(path: string, body?: object): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/api${path}`, {
      method: body ? "POST" : "GET",
      headers: body ? { "Content-Type": "application/json" } : {},
      body: body && JSON.stringify(body),
    });
  } catch {
    throw new ApiError(0, "The server did not answer. Is it running?");
  }
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = typeof data?.detail === "string" ? data.detail : "The request failed.";
    throw new ApiError(response.status, detail);
  }
  return data as T;
}
