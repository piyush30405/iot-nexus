import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter, Navigate, Route, Routes } from "react-router";

import { InviteAcceptPage } from "./auth/InviteAcceptPage";
import { LoginPage } from "./auth/LoginPage";
import { MfaEnrollPage } from "./auth/MfaEnrollPage";
import { MfaSetupRequiredPage, MfaVerifyPage } from "./auth/MfaVerifyPage";
import { RequireSession } from "./auth/RequireSession";
import { ResetPasswordPage } from "./auth/ResetPasswordPage";
import { AppShell, HomeRedirect } from "./components/AppShell";
import { NotFoundPage } from "./components/NotFoundPage";
import { AccountPage } from "./features/account/AccountPage";
import { HealthPage } from "./features/health/HealthPage";
import { AuditPage } from "./features/orgs/AuditPage";
import { InvitationsPage } from "./features/orgs/InvitationsPage";
import { MembersPage } from "./features/orgs/MembersPage";
import { OrgPage } from "./features/orgs/OrgPage";
import { PlatformPage } from "./features/platform/PlatformPage";

const queryClient = new QueryClient({ defaultOptions: { queries: { retry: 1 } } });

export function AppRoutes() {
  return (
    <Routes>
      <Route element={<AppShell />}>
        <Route index element={<HomeRedirect />} />
        <Route path="health" element={<HealthPage />} />
        <Route path="login" element={<LoginPage />} />
        <Route path="mfa/verify" element={<MfaVerifyPage />} />
        <Route path="mfa/setup-required" element={<MfaSetupRequiredPage />} />
        <Route path="mfa/enroll" element={<MfaEnrollPage />} />
        <Route path="invite" element={<InviteAcceptPage />} />
        <Route path="reset-password" element={<ResetPasswordPage />} />
        <Route element={<RequireSession />}>
          <Route path="account" element={<AccountPage />} />
          <Route path="platform" element={<PlatformPage />} />
          <Route path="orgs/:orgId" element={<OrgPage />} />
          <Route path="orgs/:orgId/members" element={<MembersPage />} />
          <Route path="orgs/:orgId/invitations" element={<InvitationsPage />} />
          <Route path="orgs/:orgId/audit" element={<AuditPage />} />
        </Route>
        <Route path="home" element={<Navigate to="/" replace />} />
        <Route path="*" element={<NotFoundPage />} />
      </Route>
    </Routes>
  );
}

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <AppRoutes />
      </BrowserRouter>
    </QueryClientProvider>
  );
}
