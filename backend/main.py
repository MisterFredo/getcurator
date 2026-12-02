import os
import sys
import importlib
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

# -------------------------------------------------------
# PATH FIX
# -------------------------------------------------------
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE_DIR)

# -------------------------------------------------------
# APP
# -------------------------------------------------------
app = FastAPI(
    title="GetCurator Backend",
    version="1.2.0",
    description="GetCurator backend API"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "https://curator-frontend-zayd.onrender.com",
        "https://curator-frontend-prod.onrender.com",
        "https://getcurator.ai",
        "https://www.getcurator.ai",

        # Render DEV
        "https://getcurator-admin.onrender.com",
        "https://getcurator-frontend.onrender.com",

        # Render PROD
        "https://getcurator-admin-prod.onrender.com",
        "https://getcurator-frontend-prod.onrender.com",

        # Local
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
# -------------------------------------------------------
# ROUTER INCLUSION HELPER
# -------------------------------------------------------
def include_router(module_path: str, prefix: str, tag: str):
    """
    Importe dynamiquement un module FastAPI et monte son router.
    Hypothèse : le module expose un attribut `router`.
    """
    mod = importlib.import_module(module_path)
    router = getattr(mod, "router")
    app.include_router(router, prefix=prefix, tags=[tag])

# -------------------------------------------------------
# MODULE REGISTRATION
# -------------------------------------------------------

# --- HEALTH
include_router("api.health", "/api/health", "HEALTH")

# --- ADMIN / PRODUCTION
include_router("api.content", "/api/content", "CONTENT")
include_router("api.acquisition", "/api/acquisition", "ACQUISITION")
include_router("api.company", "/api/company", "COMPANY")
include_router("api.contact", "/api/contact", "CONTACT")
include_router("api.topic", "/api/topic", "TOPIC")
include_router("api.cockpit", "/api/cockpit", "COCKPIT")
include_router("api.automation", "/api/automation", "AUTOMATION")
include_router("api.expertise", "/api/expertise", "EXPERTISE")
include_router("api.solution", "/api/solution", "SOLUTION")
include_router("api.concept", "/api/concept", "CONCEPT")
include_router("api.matching", "/api/matching", "MATCHING")
include_router("api.digest", "/api/digest", "DIGEST")
include_router("api.touch", "/api/touch", "TOUCH")
include_router("api.knowledge", "/api/knowledge", "KNOWLEDGE")
include_router("api.discovery", "/api/discovery", "DISCOVERY")
include_router("api.library", "/api/library", "LIBRARY")
include_router("api.source", "/api/source", "SOURCE")
include_router("api.universe", "/api/universe", "UNIVERSE")
include_router("api.translation", "/api/translation", "TRANSLATION")
include_router("api.vector", "/api/vector", "VECTOR")
include_router("api.watch", "/api/watch", "WATCH")
include_router("api.workspace", "/api/workspace", "WORKSPACE")

# --- FRONT PUBLIC (MEDIA)
include_router("api.public", "/api/public", "PUBLIC")

# --- ADMIN AUTH
include_router("api.admin", "/api/admin", "ADMIN")
include_router("api.user", "/api/user", "USER")
include_router("api.feedback", "/api/feedback", "FEEDBACK")
include_router("api.mcp", "/api/mcp", "MCP")
include_router("api.conversation", "/api/conversation", "CONVERSATION")
include_router("api.numbers", "/api/numbers", "NUMBERS")
include_router("api.production", "/api/production", "PRODUCTION")
include_router("api.editorial", "/api/editorial", "EDITORIAL")

# --- SUPPORT
include_router("api.visuals", "/api/visuals", "VISUALS")

# -------------------------------------------------------
# ROOT
# -------------------------------------------------------
@app.get("/")
def root():
    return {
        "service": "ratecard-backend",
        "status": "ok",
        "version": "1.2.0",
        "modules": [
            "content",
            "content_read",
            "topic",
            "company",
            "public",
            "visuals",
        ]
    }

# -------------------------------------------------------
# ROUTES DEBUG
# -------------------------------------------------------
@app.get("/__routes")
def list_routes():
    """
    Debug helper: liste toutes les routes montées.
    Utile pour vérifier l’enregistrement Render.
    """
    return {
        "routes": [
            {
                "path": r.path,
                "methods": list(r.methods or [])
            }
            for r in app.router.routes
        ]
    }
