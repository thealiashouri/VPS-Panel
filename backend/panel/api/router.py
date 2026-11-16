"""Aggregate API router."""

from fastapi import APIRouter

from . import apps, auth, backups, dashboard, databases, files, logs, monitoring, security, settings, ssl, tokens, users, websites

api_router = APIRouter()
for module in (
    auth,
    users,
    tokens,
    dashboard,
    websites,
    files,
    databases,
    ssl,
    backups,
    apps,
    monitoring,
    security,
    logs,
    settings,
):
    api_router.include_router(module.router)
