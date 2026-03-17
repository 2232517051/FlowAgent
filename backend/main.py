"""FlowAgent — 轻量级AI Agent工作流平台"""
import json
import time
import uuid
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from models import SessionLocal, Workflow, Execution, Settings
from engine import workflow_engine
from nodes import NODE_TYPES
from apscheduler.schedulers.asyncio import AsyncIOScheduler


# --- Pydantic Schemas ---

class WorkflowCreate(BaseModel):
    name: str
    description: str = ""
    graph: dict = {"nodes": [], "edges": []}
    variables: dict = {}
    schedule: Optional[str] = None
    webhook_path: Optional[str] = None


class WorkflowUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    graph: Optional[dict] = None
    variables: Optional[dict] = None
    schedule: Optional[str] = None
    webhook_path: Optional[str] = None
    enabled: Optional[int] = None


class ExecuteRequest(BaseModel):
    input_data: dict = {}


# --- App ---

scheduler = AsyncIOScheduler()


def sync_schedules():
    """同步数据库中的定时工作流到调度器"""
    scheduler.remove_all_jobs()
    db = SessionLocal()
    try:
        workflows = db.query(Workflow).filter(
            Workflow.schedule.isnot(None),
            Workflow.schedule != "",
            Workflow.enabled == 1,
        ).all()
        for wf in workflows:
            try:
                parts = wf.schedule.strip().split()
                if len(parts) == 5:
                    from apscheduler.triggers.cron import CronTrigger
                    trigger = CronTrigger(
                        minute=parts[0], hour=parts[1], day=parts[2],
                        month=parts[3], day_of_week=parts[4],
                    )
                    scheduler.add_job(
                        _run_scheduled, trigger=trigger,
                        args=[wf.id], id=f"wf_{wf.id}", replace_existing=True,
                    )
            except Exception as e:
                print(f"Schedule error for {wf.name}: {e}")
    finally:
        db.close()


async def _run_scheduled(workflow_id: str):
    """定时任务执行入口"""
    try:
        await workflow_engine.run(workflow_id, trigger="schedule")
    except Exception as e:
        print(f"Scheduled run failed: {e}")


@asynccontextmanager
async def lifespan(app: FastAPI):
    sync_schedules()
    scheduler.start()
    print("FlowAgent started -> http://localhost:8080")
    yield
    scheduler.shutdown()
    print("FlowAgent stopped")


app = FastAPI(title="FlowAgent", version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# --- 工作流 CRUD ---

@app.get("/api/workflows")
def list_workflows():
    db = SessionLocal()
    try:
        workflows = db.query(Workflow).order_by(Workflow.updated_at.desc()).all()
        return [
            {
                "id": w.id,
                "name": w.name,
                "description": w.description,
                "enabled": bool(w.enabled),
                "schedule": w.schedule,
                "webhook_path": w.webhook_path,
                "node_count": len(w.get_graph().get("nodes", [])),
                "created_at": w.created_at,
                "updated_at": w.updated_at,
            }
            for w in workflows
        ]
    finally:
        db.close()


@app.post("/api/workflows")
def create_workflow(data: WorkflowCreate):
    db = SessionLocal()
    try:
        wf = Workflow(
            id=str(uuid.uuid4()),
            name=data.name,
            description=data.description,
            graph=json.dumps(data.graph, ensure_ascii=False),
            variables=json.dumps(data.variables, ensure_ascii=False),
            schedule=data.schedule,
            webhook_path=data.webhook_path,
        )
        db.add(wf)
        db.commit()
        return {"id": wf.id, "name": wf.name}
    finally:
        db.close()


@app.get("/api/workflows/{workflow_id}")
def get_workflow(workflow_id: str):
    db = SessionLocal()
    try:
        wf = db.query(Workflow).filter(Workflow.id == workflow_id).first()
        if not wf:
            raise HTTPException(404, "工作流不存在")
        return {
            "id": wf.id,
            "name": wf.name,
            "description": wf.description,
            "graph": wf.get_graph(),
            "variables": json.loads(wf.variables) if wf.variables else {},
            "schedule": wf.schedule,
            "webhook_path": wf.webhook_path,
            "enabled": bool(wf.enabled),
            "created_at": wf.created_at,
            "updated_at": wf.updated_at,
        }
    finally:
        db.close()


@app.put("/api/workflows/{workflow_id}")
def update_workflow(workflow_id: str, data: WorkflowUpdate):
    db = SessionLocal()
    try:
        wf = db.query(Workflow).filter(Workflow.id == workflow_id).first()
        if not wf:
            raise HTTPException(404, "工作流不存在")
        if data.name is not None:
            wf.name = data.name
        if data.description is not None:
            wf.description = data.description
        if data.graph is not None:
            wf.set_graph(data.graph)
        if data.variables is not None:
            wf.variables = json.dumps(data.variables, ensure_ascii=False)
        if data.schedule is not None:
            wf.schedule = data.schedule
        if data.webhook_path is not None:
            wf.webhook_path = data.webhook_path
        if data.enabled is not None:
            wf.enabled = data.enabled
        wf.updated_at = time.time()
        db.commit()
        return {"id": wf.id, "name": wf.name}
    finally:
        db.close()


@app.delete("/api/workflows/{workflow_id}")
def delete_workflow(workflow_id: str):
    db = SessionLocal()
    try:
        wf = db.query(Workflow).filter(Workflow.id == workflow_id).first()
        if not wf:
            raise HTTPException(404, "工作流不存在")
        db.delete(wf)
        db.commit()
        return {"ok": True}
    finally:
        db.close()


# --- 执行 ---

@app.post("/api/workflows/{workflow_id}/run")
async def run_workflow(workflow_id: str, data: ExecuteRequest):
    try:
        result = await workflow_engine.run(
            workflow_id, input_data=data.input_data, trigger="manual"
        )
        return result
    except Exception as e:
        raise HTTPException(500, str(e))


@app.get("/api/workflows/{workflow_id}/executions")
def list_executions(workflow_id: str, limit: int = 20):
    db = SessionLocal()
    try:
        execs = (
            db.query(Execution)
            .filter(Execution.workflow_id == workflow_id)
            .order_by(Execution.created_at.desc())
            .limit(limit)
            .all()
        )
        return [
            {
                "id": e.id,
                "status": e.status,
                "trigger": e.trigger,
                "duration": (
                    round(e.finished_at - e.started_at, 3)
                    if e.finished_at and e.started_at
                    else None
                ),
                "error": e.error,
                "created_at": e.created_at,
            }
            for e in execs
        ]
    finally:
        db.close()


@app.get("/api/executions/{execution_id}")
def get_execution(execution_id: str):
    db = SessionLocal()
    try:
        e = db.query(Execution).filter(Execution.id == execution_id).first()
        if not e:
            raise HTTPException(404, "执行记录不存在")
        return {
            "id": e.id,
            "workflow_id": e.workflow_id,
            "status": e.status,
            "trigger": e.trigger,
            "input_data": json.loads(e.input_data) if e.input_data else {},
            "node_results": e.get_node_results(),
            "output": json.loads(e.output) if e.output else None,
            "error": e.error,
            "started_at": e.started_at,
            "finished_at": e.finished_at,
        }
    finally:
        db.close()


# --- Webhook 触发 ---

@app.post("/webhook/{path:path}")
async def webhook_trigger(path: str, request: Request):
    db = SessionLocal()
    try:
        wf = (
            db.query(Workflow)
            .filter(Workflow.webhook_path == path, Workflow.enabled == 1)
            .first()
        )
        if not wf:
            raise HTTPException(404, "未找到匹配的Webhook工作流")

        try:
            body = await request.json()
        except Exception:
            body = {}

        input_data = {
            "webhook_body": body,
            "webhook_headers": dict(request.headers),
            "webhook_path": path,
        }

        result = await workflow_engine.run(
            wf.id, input_data=input_data, trigger="webhook"
        )
        return result
    finally:
        db.close()


# --- 节点类型元数据 ---

@app.get("/api/node-types")
def get_node_types():
    return [
        {
            "type": key,
            "label": cls.label,
            "description": cls.description,
        }
        for key, cls in NODE_TYPES.items()
    ]


# --- 工作流模板 ---

@app.get("/api/templates")
def get_templates():
    return [
        {
            "id": "daily-news",
            "name": "每日AI新闻摘要",
            "description": "抓取HackerNews热门 → AI总结为中文 → 输出摘要",
            "graph": {
                "nodes": [
                    {
                        "id": "fetch",
                        "type": "http",
                        "position": {"x": 50, "y": 200},
                        "data": {
                            "label": "抓取HN热门",
                            "config": {
                                "method": "GET",
                                "url": "https://hacker-news.firebaseio.com/v0/topstories.json?limitToFirst=10&orderBy=%22$key%22",
                            },
                        },
                    },
                    {
                        "id": "summarize",
                        "type": "llm",
                        "position": {"x": 350, "y": 200},
                        "data": {
                            "label": "AI总结",
                            "config": {
                                "provider": "deepseek",
                                "api_key": "",
                                "system_prompt": "你是一个新闻编辑，擅长将英文科技新闻总结为简洁的中文摘要。",
                                "user_prompt": "请将以下HackerNews热门文章ID列表对应的内容总结为中文摘要，每条一句话：\n{{fetch.output.data}}",
                            },
                        },
                    },
                    {
                        "id": "output",
                        "type": "template",
                        "position": {"x": 650, "y": 200},
                        "data": {
                            "label": "格式化输出",
                            "config": {
                                "template": "📰 今日AI新闻摘要\n\n{{summarize.output.text}}",
                            },
                        },
                    },
                ],
                "edges": [
                    {"source": "fetch", "target": "summarize"},
                    {"source": "summarize", "target": "output"},
                ],
            },
        },
        {
            "id": "text-processor",
            "name": "文本处理流水线",
            "description": "输入文本 → 代码清洗 → AI改写 → 输出",
            "graph": {
                "nodes": [
                    {
                        "id": "clean",
                        "type": "code",
                        "position": {"x": 50, "y": 200},
                        "data": {
                            "label": "文本清洗",
                            "config": {
                                "code": "import re\ntext = inputs.get('input', {}).get('text', '')\ntext = re.sub(r'\\s+', ' ', text).strip()\noutput = {'text': text, 'char_count': len(text)}",
                            },
                        },
                    },
                    {
                        "id": "rewrite",
                        "type": "llm",
                        "position": {"x": 350, "y": 200},
                        "data": {
                            "label": "AI改写",
                            "config": {
                                "provider": "deepseek",
                                "api_key": "",
                                "system_prompt": "你是一个专业的文案编辑。",
                                "user_prompt": "请改写以下文本，使其更加流畅专业：\n{{clean.output.text}}",
                            },
                        },
                    },
                ],
                "edges": [
                    {"source": "clean", "target": "rewrite"},
                ],
            },
        },
        {
            "id": "conditional-flow",
            "name": "条件分支示例",
            "description": "根据输入内容判断走不同处理分支",
            "graph": {
                "nodes": [
                    {
                        "id": "check",
                        "type": "condition",
                        "position": {"x": 50, "y": 200},
                        "data": {
                            "label": "长度检查",
                            "config": {
                                "conditions": [
                                    {
                                        "field": "{{input.text}}",
                                        "operator": "is_not_empty",
                                        "value": "",
                                    }
                                ],
                            },
                        },
                    },
                    {
                        "id": "process",
                        "type": "llm",
                        "position": {"x": 350, "y": 100},
                        "data": {
                            "label": "处理文本",
                            "config": {
                                "provider": "deepseek",
                                "api_key": "",
                                "user_prompt": "总结：{{input.text}}",
                            },
                        },
                    },
                    {
                        "id": "fallback",
                        "type": "template",
                        "position": {"x": 350, "y": 300},
                        "data": {
                            "label": "默认输出",
                            "config": {
                                "template": "未提供输入文本",
                            },
                        },
                    },
                ],
                "edges": [
                    {"source": "check", "target": "process", "sourceHandle": "true"},
                    {"source": "check", "target": "fallback", "sourceHandle": "false"},
                ],
            },
        },
    ]


# --- 全局设置 API ---

@app.get("/api/settings")
def get_settings():
    db = SessionLocal()
    try:
        rows = db.query(Settings).all()
        return {r.key: r.value for r in rows}
    finally:
        db.close()


@app.put("/api/settings")
def update_settings(data: dict):
    db = SessionLocal()
    try:
        for key, value in data.items():
            existing = db.query(Settings).filter(Settings.key == key).first()
            if existing:
                existing.value = value
                existing.updated_at = time.time()
            else:
                db.add(Settings(key=key, value=value))
        db.commit()
        return {"ok": True}
    finally:
        db.close()


@app.get("/api/settings/{key}")
def get_setting(key: str):
    db = SessionLocal()
    try:
        s = db.query(Settings).filter(Settings.key == key).first()
        return {"key": key, "value": s.value if s else ""}
    finally:
        db.close()


# --- 定时任务管理 ---

@app.post("/api/workflows/{workflow_id}/schedule")
def set_schedule(workflow_id: str, data: dict):
    """设置/更新工作流定时 cron: "分 时 日 月 周" """
    db = SessionLocal()
    try:
        wf = db.query(Workflow).filter(Workflow.id == workflow_id).first()
        if not wf:
            raise HTTPException(404, "工作流不存在")
        wf.schedule = data.get("schedule", "")
        wf.updated_at = time.time()
        db.commit()
        sync_schedules()
        return {"ok": True, "schedule": wf.schedule}
    finally:
        db.close()


@app.get("/api/schedules")
def list_schedules():
    """列出所有定时任务"""
    jobs = []
    for job in scheduler.get_jobs():
        jobs.append({
            "id": job.id,
            "next_run": str(job.next_run_time) if job.next_run_time else None,
            "trigger": str(job.trigger),
        })
    return jobs


# --- 前端 ---

app.mount("/assets", StaticFiles(directory="../frontend/assets"), name="assets")


@app.get("/", response_class=HTMLResponse)
async def serve_frontend():
    with open("../frontend/index.html", "r", encoding="utf-8") as f:
        return f.read()


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8080)
