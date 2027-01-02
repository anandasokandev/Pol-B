"""API v1 root router aggregating all feature module routers."""

from fastapi import APIRouter

from app.modules.auth.router import router as auth_router
from app.modules.owner.router import router as owner_router
from app.modules.superadmin.router import public_onboarding_router
from app.modules.superadmin.router import router as superadmin_router
from app.modules.users.router import router as users_router

api_v1_router = APIRouter()
api_v1_router.include_router(auth_router)
api_v1_router.include_router(owner_router)
api_v1_router.include_router(users_router)
api_v1_router.include_router(superadmin_router)
api_v1_router.include_router(public_onboarding_router)
