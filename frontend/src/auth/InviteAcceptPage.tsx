import { useEffect, useState, type SubmitEvent } from "react";
import { Link, useNavigate } from "react-router";

import { api, takeFragmentToken } from "../api/client";
import { ROLE_LABELS } from "../api/types";
import { FormError } from "../components/FormError";
import { useRefreshSession, useSession } from "./session";
import { formValue } from "../components/forms";

interface Preview {
  organization_name: string;
  role: string;
  account_exists: boolean;
}

/** `/invite#token=…`: the token stays in memory only and travels in request bodies (P2-11). */
export function InviteAcceptPage() {
  const navigate = useNavigate();
  const refresh = useRefreshSession();
  const session = useSession();
  const [token] = useState(() => takeFragmentToken());
  const [preview, setPreview] = useState<Preview | null>(null);
  const [error, setError] = useState<unknown>(null);

  useEffect(() => {
    if (!token) return;
    api<Preview>("/api/v1/invitations/preview", { method: "POST", body: { token } })
      .then(setPreview)
      .catch(setError);
  }, [token]);

  async function accept(body: Record<string, string>) {
    setError(null);
    try {
      const r = await api<{ organization_id: string; enrollment_token: string | null }>(
        "/api/v1/invitations/accept",
        { method: "POST", body: { token, ...body } },
      );
      await refresh();
      await navigate(
        r.enrollment_token ? `/mfa/enroll#token=${r.enrollment_token}` : `/orgs/${r.organization_id}`,
      );
    } catch (e) {
      setError(e);
    }
  }

  function onSubmit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    void accept({ display_name: formValue(data, "display_name"), password: formValue(data, "password") });
  }

  if (!token)
    return (
      <section className="auth-card">
        <h1>Invitation</h1>
        <p role="alert">This invitation link is incomplete. Open the link from your e-mail again.</p>
      </section>
    );
  return (
    <section className="auth-card" aria-labelledby="invite-title">
      <h1 id="invite-title">Join {preview?.organization_name ?? "an organisation"}</h1>
      {preview && <p>You are invited as {ROLE_LABELS[preview.role] ?? preview.role}.</p>}
      {preview && !preview.account_exists && (
        <form onSubmit={onSubmit}>
          <label htmlFor="display_name">Your name</label>
          <input id="display_name" name="display_name" autoComplete="name" maxLength={100} required />
          <label htmlFor="new-password">Choose a password (at least 12 characters)</label>
          <input id="new-password" name="password" type="password" autoComplete="new-password" required />
          <button type="submit">Create account and join</button>
        </form>
      )}
      {preview?.account_exists &&
        (session.data ? (
          <button type="button" onClick={() => void accept({})}>
            Accept invitation
          </button>
        ) : (
          <p>
            You already have an account. <Link to="/login">Sign in</Link>, then open the invitation link
            again.
          </p>
        ))}
      <FormError error={error} />
    </section>
  );
}
