"""Tenant-route dependency: authenticated, MFA complete, membership resolved, permission declared.

`tenant(Permission.X, ...)` is the only way a tenant route obtains its context. The declared permissions
are attached to the dependency (`.permissions`) so T-IAM-010 can assert every route declares one.
"""

import uuid
from collections.abc import Awaitable, Callable
from typing import Annotated

from fastapi import Depends, Path, Request

from iotnexus.api.deps import authorized_principal, request_meta, services
from iotnexus.errors import PermissionDenied
from iotnexus.identity.service import Principal
from iotnexus.orgs.context import resolve
from iotnexus.orgs.policy import Permission
from iotnexus.orgs.service import Actor

TenantDep = Callable[..., Awaitable[Actor]]


def tenant(*permissions: Permission) -> TenantDep:
    if not permissions:
        raise ValueError("a tenant route must declare at least one permission (deny by default)")

    async def dependency(
        request: Request,
        org_id: Annotated[uuid.UUID, Path()],
        principal: Annotated[Principal, Depends(authorized_principal)],
    ) -> Actor:
        svc = services(request)
        async with svc.identity.engine.begin() as conn:
            ctx = await resolve(conn, principal.user_id, org_id)
        if not any(p in ctx.permissions for p in permissions):
            raise PermissionDenied()
        meta = request_meta(request)
        return Actor(ctx, meta.request_id, meta.ip)

    dependency.permissions = frozenset(permissions)  # type: ignore[attr-defined]
    return dependency
