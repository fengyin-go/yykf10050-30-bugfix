"""业务路由汇总：通用资源路由 + 复核凭据/报告签发工作台路由。"""
from __future__ import annotations

from app.routers import resource, workflow

ROUTERS = [resource, workflow]
