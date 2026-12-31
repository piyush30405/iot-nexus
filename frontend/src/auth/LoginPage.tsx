import { useState, type SubmitEvent } from "react";
import { useNavigate } from "react-router";

import { api } from "../api/client";
import type { Session } from "../api/types";
import { FormError } from "../components/FormError";
import { homePath, nextStep, useRefreshSession } from "./session";
import { formValue } from "../components/forms";

export function LoginPage() {
  const navigate = useNavigate();
  const refresh = useRefreshSession();
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  async function onSubmit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setBusy(true);
    setError(null);
    try {
      const session = await api<Session>("/api/v1/auth/login", {
        method: "POST",
        body: { email: formValue(form, "email"), password: formValue(form, "password") },
      });
      await refresh();
      const step = nextStep(session);
      await navigate(
        step === "mfa-verify"
          ? "/mfa/verify"
          : step === "mfa-setup"
            ? "/mfa/setup-required"
            : homePath(session),
      );
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="auth-card" aria-labelledby="login-title">
      <h1 id="login-title">Sign in</h1>
      <form onSubmit={(e) => void onSubmit(e)} noValidate>
        <label htmlFor="email">E-mail</label>
        <input id="email" name="email" type="email" autoComplete="username" required />
        <label htmlFor="password">Password</label>
        <input id="password" name="password" type="password" autoComplete="current-password" required />
        <FormError error={error} />
        <button type="submit" disabled={busy}>
          {busy ? "Signing in…" : "Sign in"}
        </button>
      </form>
    </section>
  );
}
