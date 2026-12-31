import { useState, type SubmitEvent } from "react";
import { useNavigate } from "react-router";

import { api } from "../api/client";
import type { Session } from "../api/types";
import { FormError } from "../components/FormError";
import { homePath, useRefreshSession } from "./session";
import { formValue } from "../components/forms";

export function MfaVerifyPage() {
  const navigate = useNavigate();
  const refresh = useRefreshSession();
  const [useRecovery, setUseRecovery] = useState(false);
  const [error, setError] = useState<unknown>(null);

  async function onSubmit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    const value = formValue(new FormData(event.currentTarget), "code").trim();
    setError(null);
    try {
      const session = await api<Session>("/api/v1/auth/mfa/verify", {
        method: "POST",
        body: useRecovery ? { recovery_code: value } : { code: value },
      });
      await refresh();
      await navigate(homePath(session));
    } catch (e) {
      setError(e);
    }
  }

  return (
    <section className="auth-card" aria-labelledby="mfa-title">
      <h1 id="mfa-title">Verify it’s you</h1>
      <p>
        {useRecovery
          ? "Enter one of your recovery codes. Each code works only once."
          : "Enter the 6-digit code from your authenticator app."}
      </p>
      <form onSubmit={(e) => void onSubmit(e)} noValidate>
        <label htmlFor="code">{useRecovery ? "Recovery code" : "Verification code"}</label>
        <input
          id="code"
          name="code"
          inputMode={useRecovery ? "text" : "numeric"}
          autoComplete="one-time-code"
          pattern={useRecovery ? undefined : "[0-9]{6}"}
          required
        />
        <FormError error={error} />
        <button type="submit">Verify</button>
      </form>
      <button
        type="button"
        className="link-button"
        onClick={() => {
          setUseRecovery(!useRecovery);
        }}
      >
        {useRecovery ? "Use an authenticator code instead" : "Use a recovery code"}
      </button>
    </section>
  );
}

export function MfaSetupRequiredPage() {
  return (
    <section className="auth-card" aria-labelledby="setup-title">
      <h1 id="setup-title">Multi-factor authentication required</h1>
      <p>
        Your account has administrator access, so it needs multi-factor authentication before you can
        continue. We sent a one-time setup link to your e-mail address. It is valid for 30 minutes.
      </p>
      <p className="muted">
        No e-mail? Ask your organisation administrator or a platform administrator for a new link.
      </p>
    </section>
  );
}
