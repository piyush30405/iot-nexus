import { useState, type SubmitEvent } from "react";
import { Link } from "react-router";

import { api, takeFragmentToken } from "../api/client";
import { FormError } from "../components/FormError";
import { formValue } from "../components/forms";

export function ResetPasswordPage() {
  const [token] = useState(() => takeFragmentToken());
  const [error, setError] = useState<unknown>(null);
  const [done, setDone] = useState(false);

  async function onSubmit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    try {
      await api("/api/v1/auth/password-reset", {
        method: "POST",
        body: { token, new_password: formValue(new FormData(event.currentTarget), "new_password") },
      });
      setDone(true);
    } catch (e) {
      setError(e);
    }
  }

  return (
    <section className="auth-card" aria-labelledby="reset-title">
      <h1 id="reset-title">Choose a new password</h1>
      {!token && <p role="alert">This reset link is incomplete. Open the link from your e-mail again.</p>}
      {done ? (
        <p role="status">
          Password changed. <Link to="/login">Sign in</Link> with your new password.
        </p>
      ) : (
        token && (
          <form onSubmit={(e) => void onSubmit(e)}>
            <label htmlFor="new-password">New password (at least 12 characters)</label>
            <input
              id="new-password"
              name="new_password"
              type="password"
              autoComplete="new-password"
              required
            />
            <FormError error={error} />
            <button type="submit">Set password</button>
          </form>
        )
      )}
    </section>
  );
}
