import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type SubmitEvent } from "react";
import { Link } from "react-router";

import { api } from "../../api/client";
import { useSession } from "../../auth/session";
import { DataState } from "../../components/DataState";
import { FormError } from "../../components/FormError";
import { formValue } from "../../components/forms";

interface MfaStatus {
  required: boolean;
  enrolled: boolean;
  verified: boolean;
  recovery_codes_remaining: number;
}

/** Re-authentication (D-31): password, plus a current code when MFA is on; valid for 10 minutes. */
function Reauth({ mfa, onDone }: { mfa: boolean; onDone: () => void }) {
  const client = useQueryClient();
  const reauth = useMutation({
    mutationFn: (body: { password: string; totp_code?: string }) =>
      api("/api/v1/auth/reauth", { method: "POST", body }),
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: ["session"] });
      onDone();
    },
  });
  function onSubmit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const code = formValue(data, "totp_code").trim();
    reauth.mutate({ password: formValue(data, "password"), ...(code ? { totp_code: code } : {}) });
  }
  return (
    <form onSubmit={onSubmit} aria-label="Confirm your identity">
      <p>Confirm your identity to continue (valid for 10 minutes).</p>
      <label htmlFor="reauth-password">Current password</label>
      <input id="reauth-password" name="password" type="password" autoComplete="current-password" required />
      {mfa && (
        <>
          <label htmlFor="reauth-code">Authenticator code</label>
          <input id="reauth-code" name="totp_code" inputMode="numeric" pattern="[0-9]{6}" required />
        </>
      )}
      <FormError error={reauth.error} />
      <button type="submit">Confirm</button>
    </form>
  );
}

export function AccountPage() {
  const session = useSession();
  const mfa = useQuery({ queryKey: ["mfa"], queryFn: () => api<MfaStatus>("/api/v1/auth/mfa") });
  const [done, setDone] = useState(false);
  const change = useMutation({
    mutationFn: (new_password: string) =>
      api("/api/v1/auth/password", { method: "POST", body: { new_password } }),
    onSuccess: () => {
      setDone(true);
    },
  });
  const reauthValid =
    session.data?.reauth_valid_until !== null &&
    session.data?.reauth_valid_until !== undefined &&
    new Date(session.data.reauth_valid_until) > new Date();

  function onSubmit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    change.mutate(formValue(data, "new_password"));
  }

  return (
    <section aria-labelledby="account-title">
      <h1 id="account-title">Your account</h1>
      <DataState
        status={session.isPending || mfa.isPending ? "loading" : mfa.isError ? "error" : "success"}
        subject="account"
        onRetry={() => void mfa.refetch()}
      >
        <dl className="facts">
          <dt>Name</dt>
          <dd>{session.data?.user.display_name}</dd>
          <dt>E-mail</dt>
          <dd>{session.data?.user.email}</dd>
          <dt>Multi-factor authentication</dt>
          <dd>
            {mfa.data?.enrolled
              ? `On (${String(mfa.data.recovery_codes_remaining)} recovery codes left)`
              : mfa.data?.required
                ? "Required, not set up"
                : "Off (optional for your role)"}
          </dd>
        </dl>
        <h2>Security changes</h2>
        {!reauthValid ? (
          <Reauth mfa={Boolean(mfa.data?.enrolled)} onDone={() => undefined} />
        ) : (
          <>
            <form onSubmit={onSubmit} aria-label="Change password">
              <label htmlFor="new-password">New password (at least 12 characters)</label>
              <input
                id="new-password"
                name="new_password"
                type="password"
                autoComplete="new-password"
                required
              />
              <FormError error={change.error} />
              {done && <p role="status">Password changed. Other sessions were signed out.</p>}
              <button type="submit">Change password</button>
            </form>
            <p>
              <Link to="/mfa/enroll">
                {mfa.data?.enrolled ? "Replace authenticator" : "Set up an authenticator"}
              </Link>
            </p>
          </>
        )}
      </DataState>
    </section>
  );
}
