import type { Status, Step } from "./api";

export const STATUS: Record<Status, string> = {
  investigating: "Investigating",
  awaiting_approval: "Needs approval",
  opening: "Opening pull request",
  opened: "Pull request open",
  rejected: "Fix rejected",
  closed: "No code change",
  failed: "Stopped",
};

const ACTION: Record<string, string> = {
  rollback: "Undo the deploy",
  config_change: "Change a setting",
  operator_action: "Work on the running system",
  contact_provider: "Contact the provider",
  none: "No fix proposed",
};

const TOOL: Record<string, string> = {
  search_logs: "Searched the logs",
  query_metrics: "Read the metrics",
  list_deploys: "Listed recent deploys",
  get_diff: "Read a code change",
  search_knowledge: "Searched the runbooks",
};

export const words = (name: string) => name.replaceAll("_", " ");
/** Such as "Missing reference data in payments". */
export function causeName(f: { fault_type: string; component: string | null }) {
  if (f.fault_type === "unknown") return "Cause not found";
  const place = f.component && !["none", "unknown"].includes(f.component) ? ` in ${f.component}` : "";
  return words(f.fault_type) + place;
}
export const actionName = (action: string) => ACTION[action] ?? words(action);
export const toolName = (tool: string) => TOOL[tool] ?? words(tool);
export const clock = (iso: string) => new Date(iso).toLocaleTimeString();
export const dateTime = (iso: string) =>
  new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });

export function ago(iso: string) {
  const minutes = Math.floor((Date.now() - Date.parse(iso)) / 60_000);
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes} min ago`;
  if (minutes < 24 * 60) return `${Math.floor(minutes / 60)} h ago`;
  return dateTime(iso);
}

/** What an evidence ID points to. The server decides nothing by this; it is only a label. */
export function sourceKind(id: string) {
  if (id.startsWith("metric:")) return "Metric";
  if (id.startsWith("dep-")) return "Deploy";
  if (/^[0-9a-f]{40}$/.test(id)) return "Code change";
  if (/^[0-9a-f]{32}$/.test(id)) return "Log";
  return "Source";
}

export function describe(step: Step): string {
  switch (step.kind) {
    case "started":
      return `Started by ${step.by}`;
    case "attempt":
      return "The agent began";
    case "tool":
      return toolName(step.tool ?? "") + (step.failed ? ", but it failed" : "");
    case "report":
      return "Reported the cause";
    case "status":
      return STATUS[step.status!] + (step.note ? `: ${step.note}` : "");
    case "decision":
      return `${step.approved ? "Approved" : "Rejected"} by ${step.by}`;
    case "retry":
      return `Tried again by ${step.by}`;
  }
}
