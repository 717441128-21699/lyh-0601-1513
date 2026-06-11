from fastapi import FastAPI

from app.routers.feedback_router import router as feedback_router
from app.routers.match_router import router as match_router
from app.routers.parse_router import router as parse_router
from app.routers.rank_router import router as rank_router
from app.routers.suspicion_router import router as suspicion_router

app = FastAPI(
    title="AI 简历筛选服务",
    description="为招聘系统提供简历解析、岗位匹配、候选人排序、疑点提示和人工反馈能力",
    version="1.0.0",
)

app.include_router(parse_router)
app.include_router(match_router)
app.include_router(rank_router)
app.include_router(suspicion_router)
app.include_router(feedback_router)


@app.get("/health", summary="健康检查")
def health_check() -> dict:
    return {"status": "ok", "service": "ai-resume-screener"}
