"""The single place that turns platform DB credentials into an engine factory (P2-6).

Import-linter allows exactly one edge into this module: `iotnexus.api.app -> iotnexus.ops.platform.wiring`.
"""

from collections.abc import Callable

from sqlalchemy.ext.asyncio import AsyncEngine

from iotnexus.clock import Clock
from iotnexus.mail import Mailer
from iotnexus.ops.platform.db import PlatformDbSettings, create_platform_engine
from iotnexus.ops.platform.service import PlatformService


def build_platform_service(
    clock: Clock,
    mailer: Mailer,
    public_origin: str,
    engine_factory: Callable[[], AsyncEngine] | None = None,
) -> PlatformService:
    factory = engine_factory or (lambda: create_platform_engine(PlatformDbSettings()))
    return PlatformService(factory, clock, mailer, public_origin)
