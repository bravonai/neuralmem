"""NeuralMem Dashboard Server — FastAPI application with REST API routes.

Provides health checks, memory browsing, knowledge graph stats,
metrics exposure, and recall endpoints for the web dashboard.

Security: Optional ``auth_manager`` enables Bearer-token authentication on
all ``/api/*`` routes (READER for GET, WRITER for write methods). Optional
``rate_limiter`` adds per-key token-bucket throttling. Defaults preserve
backwards compatibility (no auth, no limits) so embedded use keeps working;
production deployments should pass both.
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import TYPE_CHECKING

from fastapi import FastAPI, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse
from starlette.staticfiles import StaticFiles

if TYPE_CHECKING:
    from neuralmem.auth import AuthManager, RateLimiter
    from neuralmem.core.memory import NeuralMem

_logger = logging.getLogger(__name__)

_STATIC_DIR = Path(__file__).parent / "static"

# 写操作的 HTTP 方法集合 —— 需要 WRITER 角色
_WRITE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


class DashboardServer:
    """Dashboard server that creates a FastAPI application with API routes.

    Parameters
    ----------
    mem:
        A ``NeuralMem`` instance used to back all API endpoints.
    auth_manager:
        Optional ``AuthManager``. When provided, all ``/api/*`` routes require
        ``Authorization: Bearer <key>`` and validate against the manager.
        GET methods need ``Role.READER`` or higher; write methods need
        ``Role.WRITER`` or higher.
    rate_limiter:
        Optional ``RateLimiter``. When provided alongside ``auth_manager``,
        each authenticated request consumes one token from the per-API-key
        bucket. Exhausted buckets return 429.
    """

    def __init__(
        self,
        mem: NeuralMem,
        *,
        auth_manager: AuthManager | None = None,
        rate_limiter: RateLimiter | None = None,
    ) -> None:
        self.mem = mem
        self.auth_manager = auth_manager
        self.rate_limiter = rate_limiter
        self.app = FastAPI(
            title="NeuralMem Dashboard",
            version="0.7.0",
        )
        if auth_manager is not None:
            self._install_auth_middleware()
        self._setup_routes()

    def _install_auth_middleware(self) -> None:
        """Install Bearer-token + role + rate-limit middleware on /api/*."""
        from neuralmem.auth.rbac import Role

        auth = self.auth_manager
        rl = self.rate_limiter
        assert auth is not None  # 由调用点保证

        @self.app.middleware("http")
        async def auth_middleware(request: Request, call_next):
            path = request.url.path
            # 公开路由: SPA 首页和静态资源不要求认证
            if not path.startswith("/api/"):
                return await call_next(request)

            header = request.headers.get("authorization", "")
            if not header.lower().startswith("bearer "):
                return JSONResponse(
                    {"error": "missing or malformed Authorization header"},
                    status_code=401,
                )
            key = header.split(" ", 1)[1].strip()
            api_key = auth.validate_key(key)
            if api_key is None:
                return JSONResponse(
                    {"error": "invalid api key"}, status_code=401,
                )

            required = (
                Role.WRITER
                if request.method.upper() in _WRITE_METHODS
                else Role.READER
            )
            if api_key.role < required:
                return JSONResponse(
                    {"error": f"role {api_key.role.name} insufficient; need {required.name}"},
                    status_code=403,
                )

            if rl is not None:
                allowed, info = rl.consume(api_key.key)
                if not allowed:
                    return JSONResponse(
                        {
                            "error": "rate limit exceeded",
                            "retry_after": info.get("retry_after"),
                        },
                        status_code=429,
                    )

            return await call_next(request)

    # ------------------------------------------------------------------
    # Route setup
    # ------------------------------------------------------------------

    def _setup_routes(self) -> None:
        """Register all API and static-file routes."""

        @self.app.get("/", response_class=HTMLResponse)
        async def index() -> HTMLResponse:
            """Serve the dashboard single-page application."""
            html_path = _STATIC_DIR / "index.html"
            return HTMLResponse(content=html_path.read_text(encoding="utf-8"))

        @self.app.get("/api/health")
        async def api_health() -> JSONResponse:
            """Return health check results."""
            from neuralmem.ops.health import HealthChecker

            checker = HealthChecker(
                storage=self.mem.storage,
                embedder=self.mem.embedding,
                graph=self.mem.graph,
            )
            report = checker.check()
            return JSONResponse(
                {
                    "status": report.status.value,
                    "checks": report.checks,
                    "details": report.details,
                }
            )

        @self.app.get("/api/metrics")
        async def api_metrics() -> JSONResponse:
            """Return collected metrics as JSON."""
            metrics_data = self.mem.metrics.get_metrics()
            return JSONResponse(metrics_data)

        @self.app.get("/api/memories")
        async def api_memories(
            limit: int = Query(default=50, ge=1, le=500),
            offset: int = Query(default=0, ge=0),
        ) -> JSONResponse:
            """List memories with pagination."""
            all_memories = self.mem.storage.list_memories(limit=limit + offset)
            page = all_memories[offset : offset + limit]
            items = []
            for m in page:
                items.append(
                    {
                        "id": m.id,
                        "content": m.content,
                        "memory_type": m.memory_type.value,
                        "scope": m.scope.value,
                        "user_id": m.user_id,
                        "importance": m.importance,
                        "is_active": m.is_active,
                        "tags": list(m.tags),
                        "created_at": m.created_at.isoformat(),
                        "access_count": m.access_count,
                    }
                )
            return JSONResponse(
                {
                    "memories": items,
                    "total": len(all_memories),
                    "limit": limit,
                    "offset": offset,
                }
            )

        @self.app.get("/api/graph/stats")
        async def api_graph_stats() -> JSONResponse:
            """Return knowledge graph statistics."""
            stats = self.mem.graph.get_stats()
            return JSONResponse(stats)

        @self.app.post("/api/recall")
        async def api_recall(request: Request) -> JSONResponse:
            """Search memories via recall endpoint."""
            body = await request.json()
            query = body.get("query", "")
            user_id = body.get("user_id")
            limit = body.get("limit", 10)

            if not query:
                return JSONResponse(
                    {"error": "query is required"}, status_code=400
                )

            results = self.mem.recall(
                query, user_id=user_id, limit=limit
            )
            items = []
            for r in results:
                items.append(
                    {
                        "memory": {
                            "id": r.memory.id,
                            "content": r.memory.content,
                            "memory_type": r.memory.memory_type.value,
                            "importance": r.memory.importance,
                            "tags": list(r.memory.tags),
                        },
                        "score": r.score,
                        "retrieval_method": r.retrieval_method,
                        "explanation": r.explanation,
                    }
                )
            return JSONResponse({"results": items, "count": len(items)})

        @self.app.get("/api/config")
        async def api_config() -> JSONResponse:
            """Return current NeuralMem configuration (non-sensitive fields)."""
            cfg = self.mem.config
            safe_fields = {
                "db_path": cfg.db_path,
                "embedding_model": cfg.embedding_model,
                "embedding_provider": cfg.embedding_provider,
                "embedding_dim": cfg.embedding_dim,
                "conflict_threshold_low": cfg.conflict_threshold_low,
                "conflict_threshold_high": cfg.conflict_threshold_high,
                "enable_importance_reinforcement": cfg.enable_importance_reinforcement,
                "reinforcement_boost": cfg.reinforcement_boost,
                "enable_reranker": cfg.enable_reranker,
                "default_search_limit": cfg.default_search_limit,
                "min_score": cfg.min_score,
                "enable_metrics": cfg.enable_metrics,
                "llm_extractor": cfg.llm_extractor,
            }
            return JSONResponse(safe_fields)

        # Mount static files last so API routes take priority
        self.app.mount(
            "/static",
            StaticFiles(directory=str(_STATIC_DIR)),
            name="dashboard-static",
        )

    def get_app(self) -> FastAPI:
        """Return the configured FastAPI application."""
        return self.app
