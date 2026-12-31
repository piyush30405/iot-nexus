import { ApiError } from "../api/client";

const ISSUES: Record<string, string> = {
  too_short: "is too short (at least 12 characters)",
  too_long: "is too long",
  too_common: "is too common or matches your e-mail address",
  invalid: "is not valid",
  required: "is required",
};

/** Accessible error summary for a failed request. Messages come from stable codes, never raw server text. */
export function FormError({ error }: { error: unknown }) {
  if (!error) return null;
  let text = "Something went wrong. Please try again.";
  if (error instanceof ApiError) {
    if (error.code === "login_locked" || error.code === "rate_limited")
      text = `Too many attempts. Try again in ${String(error.retryAfterS ?? 60)} seconds.`;
    else if (error.code === "network_error") text = error.message;
    else if (error.details.length)
      text = error.details
        .map((d) => `${d.field.replace("_", " ")} ${ISSUES[d.issue] ?? "is not valid"}`)
        .join("; ");
    else text = error.message;
  }
  return (
    <p role="alert" className="notice notice-error">
      {text}
    </p>
  );
}
