import { useEffect, useState, type SubmitEvent } from "react";
import { useNavigate } from "react-router";

import { api, takeFragmentToken } from "../api/client";
import { FormError } from "../components/FormError";
import { useRefreshSession, useSession, homePath } from "./session";
import { formValue } from "../components/forms";

interface Start {
  secret: string;
  otpauth_uri: string;
  qr_svg: string;
}

/** Enrolment: start (needs the e-mailed proof for admins, D-29) → scan → confirm → recovery codes shown once. */
export function MfaEnrollPage() {
  const navigate = useNavigate();
  const refresh = useRefreshSession();
  const session = useSession();
  const [token] = useState(() => takeFragmentToken());
  const [start, setStart] = useState<Start | null>(null);
  const [codes, setCodes] = useState<string[] | null>(null);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<unknown>(null);

  useEffect(() => {
    let active = true;
    api<Start>("/api/v1/auth/mfa/totp/enroll", {
      method: "POST",
      body: token ? { enrollment_token: token } : {},
    })
      .then((s) => {
        if (active) setStart(s);
      })
      .catch((e: unknown) => {
        if (active) setError(e);
      });
    return () => {
      active = false;
    };
  }, [token]);

  async function onConfirm(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    const code = formValue(new FormData(event.currentTarget), "code").trim();
    setError(null);
    try {
      const result = await api<{ recovery_codes: string[] }>("/api/v1/auth/mfa/totp/confirm", {
        method: "POST",
        body: token ? { code, enrollment_token: token } : { code },
      });
      setCodes(result.recovery_codes);
    } catch (e) {
      setError(e);
    }
  }

  async function finish() {
    await refresh();
    const fresh = await session.refetch();
    await navigate(fresh.data ? homePath(fresh.data) : "/login");
  }

  if (codes)
    return (
      <section className="auth-card" aria-labelledby="codes-title">
        <h1 id="codes-title">Save your recovery codes</h1>
        <p>Each code works once if you lose your authenticator. They are shown only now.</p>
        <ul className="recovery-codes">
          {codes.map((c) => (
            <li key={c}>
              <code>{c}</code>
            </li>
          ))}
        </ul>
        <label className="checkbox">
          <input
            type="checkbox"
            checked={saved}
            onChange={(e) => {
              setSaved(e.target.checked);
            }}
          />{" "}
          I have saved these codes somewhere safe
        </label>
        <button type="button" disabled={!saved} onClick={() => void finish()}>
          Continue
        </button>
      </section>
    );

  return (
    <section className="auth-card" aria-labelledby="enroll-title">
      <h1 id="enroll-title">Set up multi-factor authentication</h1>
      {!start && !error && <p role="status">Preparing your setup…</p>}
      {start && (
        <>
          <p>Scan this code with your authenticator app, or enter the key manually.</p>
          <img
            className="qr"
            alt="QR code for your authenticator app"
            src={`data:image/svg+xml;charset=utf-8,${encodeURIComponent(start.qr_svg)}`}
            width={200}
            height={200}
          />
          <p>
            Setup key: <code aria-label="Setup key">{start.secret}</code>
          </p>
          <form onSubmit={(e) => void onConfirm(e)} noValidate>
            <label htmlFor="code">6-digit code from the app</label>
            <input
              id="code"
              name="code"
              inputMode="numeric"
              autoComplete="one-time-code"
              pattern="[0-9]{6}"
              required
            />
            <button type="submit">Confirm</button>
          </form>
        </>
      )}
      <FormError error={error} />
    </section>
  );
}
