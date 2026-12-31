import { Navigate, Outlet, useLocation } from "react-router";

import { DataState } from "../components/DataState";
import { nextStep, useSession } from "./session";

/** Gate for signed-in pages. Pending MFA is routed to the MFA step instead of rendering anything. */
export function RequireSession() {
  const session = useSession();
  const location = useLocation();
  if (session.isPending) return <DataState status="loading" subject="your session" />;
  if (session.isError)
    return (
      <DataState
        status="error"
        subject="your session"
        errorMessage="Could not check your session. The server may be unavailable."
        onRetry={() => void session.refetch()}
      />
    );
  const step = nextStep(session.data);
  if (step === "login") return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  if (step === "mfa-verify") return <Navigate to="/mfa/verify" replace />;
  if (step === "mfa-setup") return <Navigate to="/mfa/setup-required" replace />;
  return <Outlet />;
}
