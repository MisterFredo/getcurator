# backend/api/automation/__init__.py

from fastapi import APIRouter
from api.automation.routes import router as automation_routes

router = APIRouter()
router.include_router(automation_routes)
