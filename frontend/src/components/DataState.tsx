import type { ReactNode } from "react";

/** One component for the five view states every data view must handle (ENGINEERING_STANDARDS §3, NFR-UX-002). */
export type DataStatus = "loading" | "error" | "empty" | "success";

interface Props {
  status: DataStatus;
  /** What is being loaded, e.g. "system health". */
  subject: string;
  errorMessage?: string | undefined;
  onRetry?: (() => void) | undefined;
  emptyMessage?: string | undefined;
  /** Shown above successful content when the data may be out of date. */
  staleMessage?: string | undefined;
  children?: ReactNode;
}

export function DataState({
  status,
  subject,
  errorMessage,
  onRetry,
  emptyMessage,
  staleMessage,
  children,
}: Props) {
  switch (status) {
    case "loading":
      return (
        <p role="status" className="muted">
          Loading {subject}…
        </p>
      );
    case "error":
      return (
        <div role="alert" className="notice notice-error">
          <p>{errorMessage ?? `Could not load ${subject}.`}</p>
          {onRetry && (
            <button type="button" onClick={onRetry}>
              Retry
            </button>
          )}
        </div>
      );
    case "empty":
      return <p className="muted">{emptyMessage ?? `No ${subject} to show.`}</p>;
    case "success":
      return (
        <>
          {staleMessage && (
            <p role="status" className="notice notice-warn">
              {staleMessage}
            </p>
          )}
          {children}
        </>
      );
  }
}
