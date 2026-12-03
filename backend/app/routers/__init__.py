"""业务路由汇总：所有模块共用一套资源路由，由领域服务完成分派。"""
from __future__ import annotations

from app.routers import resource

ROUTERS = [resource]

# 评审资料包和签收回执的路径比 /api/{module} 更长，但注册在同一资源路由文件里，
# 由 main 统一挂载；这里额外导出供 main 注册。
EXTRA_ROUTERS = [resource.router_pending, resource.router_packet, resource.router_receipt]
