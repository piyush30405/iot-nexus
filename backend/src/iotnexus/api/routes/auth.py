"""`/api/v1/auth/*` self-service routes (AUTHZ_MODEL §2.2 / §2.4, ADR-0006)."""

from typing import Annotated

from fastapi import APIRouter, Depends, Response, status

from iotnexus.api.deps import (
    Services,
    authorized_principal,
    current_principal,
    request_meta,
    require_origin,
    services,
)
from iotnexus.api.security import clear_session_cookies, csrf_token, set_session_cookies
from iotnexus.errors import ReauthRequired
from iotnexus.identity.schemas import (
    LoginRequest,
    MembershipView,
    MfaView,
    PasswordChangeRequest,
    PasswordResetRequest,
    ReauthRequest,
    SessionView,
    UserView,
)
from iotnexus.identity.service import Principal, RequestMeta
from iotnexus.identity.sessions import REAUTH_WINDOW
from iotnexus.orgs.memberships import user_memberships
from iotnexus.orgs.policy import permissions_for

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])
PrincipalDep = Annotated[Principal, Depends(current_principal)]  # §2.2 self-service, MFA may be pending
AuthorizedDep = Annotated[Principal, Depends(authorized_principal)]  # MFA complete
MetaDep = Annotated[RequestMeta, Depends(request_meta)]
ServicesDep = Annotated[Services, Depends(services)]


async def session_view(svc: Services, principal: Principal) -> SessionView:
    async with svc.identity.engine.begin() as conn:
        memberships = await user_memberships(conn, principal.user_id)
    mfa = await svc.mfa.state(principal)
    session = principal.session
    return SessionView(
        user=UserView(
            id=principal.user.id,
            email=principal.user.email,
            display_name=principal.user.display_name,
            is_platform_admin=principal.user.is_platform_admin,
        ),
        memberships=[
            MembershipView(
                organization_id=m.organization_id,
                organization_name=m.organization_name,
                organization_status=m.organization_status,
                role=m.role,
                permissions=sorted(p.value for p in permissions_for(m.role)),
            )
            for m in memberships
        ],
        mfa=MfaView(required=mfa.required, enrolled=mfa.enrolled, verified=mfa.verified),
        csrf_token=csrf_token(svc.session_key, session.id),
        idle_expires_at=session.idle_expires_at,
        absolute_expires_at=session.absolute_expires_at,
        reauth_valid_until=session.reauth_at + REAUTH_WINDOW if session.reauth_at else None,
    )


@router.post("/login", dependencies=[Depends(require_origin)])
async def login(body: LoginRequest, response: Response, svc: ServicesDep, meta: MetaDep) -> SessionView:
    token, principal = await svc.identity.login(body.email, body.password, meta)
    set_session_cookies(response, token, csrf_token(svc.session_key, principal.session.id))
    response.headers["Cache-Control"] = "no-store"
    return await session_view(svc, principal)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(principal: PrincipalDep, svc: ServicesDep, meta: MetaDep) -> Response:
    await svc.identity.logout(principal, meta)
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    clear_session_cookies(response)
    return response


@router.get("/session")
async def get_session(principal: PrincipalDep, svc: ServicesDep, response: Response) -> SessionView:
    response.headers["Cache-Control"] = "no-store"
    return await session_view(svc, principal)


@router.post("/reauth", status_code=status.HTTP_204_NO_CONTENT)
async def reauth(body: ReauthRequest, principal: AuthorizedDep, svc: ServicesDep, meta: MetaDep) -> None:
    """D-31: password, plus a current TOTP code when MFA is enabled; valid for 10 minutes."""
    if not await svc.identity.reauthenticate(principal, body.password, body.totp_code, meta):
        raise ReauthRequired("Re-authentication failed.")


@router.post("/password", status_code=status.HTTP_204_NO_CONTENT)
async def change_password(
    body: PasswordChangeRequest, principal: AuthorizedDep, svc: ServicesDep, meta: MetaDep
) -> Response:
    token = await svc.identity.change_password(principal, body.new_password, meta)
    principal = await svc.identity.authenticate(token)
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    set_session_cookies(response, token, csrf_token(svc.session_key, principal.session.id))
    return response


@router.post(
    "/password-reset", status_code=status.HTTP_204_NO_CONTENT, dependencies=[Depends(require_origin)]
)
async def password_reset(body: PasswordResetRequest, svc: ServicesDep, meta: MetaDep) -> Response:
    """Public: completes a one-time reset link issued by the platform CLI (D-30). Then sign in normally."""
    await svc.identity.complete_password_reset(body.token, body.new_password, meta)
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    response.headers["Cache-Control"] = "no-store"
    return response
