"""`/api/v1/auth/mfa/*` (AUTHZ_MODEL §2.2, ADR-0006 C-6.1, D-29, D-31). Secret-bearing responses: no-store."""

from typing import Annotated

from fastapi import APIRouter, Depends, Response, status

from iotnexus.api.deps import Services, authorized_principal, current_principal, request_meta, services
from iotnexus.api.routes.auth import session_view
from iotnexus.api.security import csrf_token, set_session_cookies
from iotnexus.identity.mfa_schemas import (
    EnrollConfirmRequest,
    EnrollStartRequest,
    EnrollStartView,
    MfaStatusView,
    RecoveryCodesView,
    VerifyRequest,
)
from iotnexus.identity.schemas import SessionView
from iotnexus.identity.service import Principal, RequestMeta

router = APIRouter(prefix="/api/v1/auth/mfa", tags=["mfa"])
PendingDep = Annotated[Principal, Depends(current_principal)]
AuthorizedDep = Annotated[Principal, Depends(authorized_principal)]
MetaDep = Annotated[RequestMeta, Depends(request_meta)]
ServicesDep = Annotated[Services, Depends(services)]


def _no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"


@router.get("")
async def status_(principal: PendingDep, svc: ServicesDep) -> MfaStatusView:
    s = await svc.mfa.state(principal)
    return MfaStatusView(
        required=s.required,
        enrolled=s.enrolled,
        verified=s.verified,
        pending=s.pending,
        recovery_codes_remaining=s.recovery_codes_remaining,
    )


@router.post("/totp/enroll")
async def enroll(
    body: EnrollStartRequest, principal: PendingDep, svc: ServicesDep, meta: MetaDep, response: Response
) -> EnrollStartView:
    start = await svc.mfa.start_enrollment(principal, body.enrollment_token, meta)
    _no_store(response)
    return EnrollStartView(secret=start.secret_b32, otpauth_uri=start.otpauth_uri, qr_svg=start.qr_svg)


@router.post("/totp/confirm")
async def confirm(
    body: EnrollConfirmRequest, principal: PendingDep, svc: ServicesDep, meta: MetaDep, response: Response
) -> RecoveryCodesView:
    token, codes = await svc.mfa.confirm_enrollment(principal, body.code, body.enrollment_token, meta)
    rotated = await svc.identity.authenticate(token)
    set_session_cookies(response, token, csrf_token(svc.session_key, rotated.session.id))
    _no_store(response)
    return RecoveryCodesView(recovery_codes=codes)


@router.post("/verify")
async def verify(
    body: VerifyRequest, principal: PendingDep, svc: ServicesDep, meta: MetaDep, response: Response
) -> SessionView:
    token = await svc.mfa.verify(principal, body.code, body.recovery_code, meta)
    rotated = await svc.identity.authenticate(token)
    set_session_cookies(response, token, csrf_token(svc.session_key, rotated.session.id))
    _no_store(response)
    return await session_view(svc, rotated)


@router.post("/recovery-codes")
async def regenerate(
    principal: AuthorizedDep, svc: ServicesDep, meta: MetaDep, response: Response
) -> RecoveryCodesView:
    codes = await svc.mfa.regenerate_recovery_codes(principal, meta)
    _no_store(response)
    return RecoveryCodesView(recovery_codes=codes)


@router.delete("", status_code=status.HTTP_204_NO_CONTENT)
async def disable(principal: AuthorizedDep, svc: ServicesDep, meta: MetaDep) -> None:
    await svc.mfa.disable(principal, meta)
