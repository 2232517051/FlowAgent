"""FlowAgent DAG 工作流引擎"""
import asyncio
import json
import time
import uuid
from collections import defaultdict, deque
from typing import Optional

from models import SessionLocal, Workflow, Execution
from nodes import NODE_TYPES, NodeResult


class WorkflowEngine:
    """DAG工作流执行引擎"""

    async def run(
        self,
        workflow_id: str,
        input_data: Optional[dict] = None,
        trigger: str = "manual",
    ) -> dict:
        """执行工作流"""
        db = SessionLocal()
        try:
            wf = db.query(Workflow).filter(Workflow.id == workflow_id).first()
            if not wf:
                raise ValueError(f"工作流 {workflow_id} 不存在")

            graph = wf.get_graph()
            nodes = graph.get("nodes", [])
            edges = graph.get("edges", [])

            # 创建执行记录
            execution = Execution(
                id=str(uuid.uuid4()),
                workflow_id=workflow_id,
                status="running",
                trigger=trigger,
                input_data=json.dumps(input_data or {}, ensure_ascii=False),
                started_at=time.time(),
            )
            db.add(execution)
            db.commit()

            try:
                # 执行DAG
                result = await self._execute_dag(nodes, edges, input_data or {})

                execution.status = "completed"
                execution.output = json.dumps(
                    result.get("final_output", ""), ensure_ascii=False
                )
                execution.set_node_results(result.get("node_results", {}))

            except Exception as e:
                execution.status = "failed"
                execution.error = str(e)
                result = {"error": str(e)}

            execution.finished_at = time.time()
            db.commit()

            return {
                "execution_id": execution.id,
                "status": execution.status,
                "duration": execution.finished_at - execution.started_at,
                **result,
            }

        finally:
            db.close()

    async def _execute_dag(
        self, nodes: list, edges: list, input_data: dict
    ) -> dict:
        """拓扑排序 + 顺序执行DAG"""
        if not nodes:
            return {"final_output": None, "node_results": {}}

        # 构建邻接表和入度
        node_map = {n["id"]: n for n in nodes}
        adj = defaultdict(list)  # source -> [(target, source_handle)]
        in_degree = defaultdict(int)

        for n in nodes:
            in_degree[n["id"]] = in_degree.get(n["id"], 0)

        for e in edges:
            source = e["source"]
            target = e["target"]
            source_handle = e.get("sourceHandle", "default")
            adj[source].append((target, source_handle))
            in_degree[target] = in_degree.get(target, 0) + 1

        # 拓扑排序 (Kahn's algorithm)
        queue = deque([nid for nid, deg in in_degree.items() if deg == 0])
        exec_order = []

        while queue:
            nid = queue.popleft()
            exec_order.append(nid)
            for target, _ in adj[nid]:
                in_degree[target] -= 1
                if in_degree[target] == 0:
                    queue.append(target)

        if len(exec_order) != len(nodes):
            raise ValueError("工作流中存在循环依赖")

        # 按拓扑顺序执行
        context = {"input": input_data}
        node_results = {}
        last_output = None

        for nid in exec_order:
            node_def = node_map[nid]
            node_type = node_def.get("type", "")
            config = node_def.get("data", {}).get("config", {})

            # 检查条件分支 — 如果上游是condition节点，检查是否应该执行
            if not self._should_execute(nid, edges, node_results, context):
                node_results[nid] = {
                    "status": "skipped",
                    "output": None,
                    "duration": 0,
                }
                context[nid] = {"output": None, "status": "skipped"}
                continue

            # 创建节点实例
            node_cls = NODE_TYPES.get(node_type)
            if not node_cls:
                node_results[nid] = {
                    "status": "error",
                    "error": f"未知节点类型: {node_type}",
                    "duration": 0,
                }
                continue

            node = node_cls(nid, config)

            # 执行
            start = time.time()
            result = await node.execute(context)
            duration = time.time() - start

            node_results[nid] = {
                "status": "completed" if result.success else "failed",
                "output": result.output,
                "error": result.error,
                "duration": round(duration, 3),
            }

            # 将输出写入context供下游使用
            context[nid] = {
                "output": result.output,
                "status": "completed" if result.success else "failed",
            }

            if result.success:
                last_output = result.output

            # 如果节点失败且不是条件节点，中断执行
            if not result.success and node_type != "condition":
                raise RuntimeError(
                    f"节点 {node_def.get('data', {}).get('label', nid)} 执行失败: {result.error}"
                )

        return {"final_output": last_output, "node_results": node_results}

    def _should_execute(
        self, node_id: str, edges: list, node_results: dict, context: dict
    ) -> bool:
        """检查条件分支：如果上游是condition节点，只有匹配的分支才执行"""
        for e in edges:
            if e["target"] == node_id:
                source_id = e["source"]
                source_handle = e.get("sourceHandle", "default")

                # 检查上游是否被跳过
                if source_id in node_results:
                    if node_results[source_id].get("status") == "skipped":
                        return False

                # 检查条件分支
                if source_handle in ("true", "false"):
                    source_ctx = context.get(source_id, {})
                    source_output = source_ctx.get("output", {})
                    if isinstance(source_output, dict):
                        branch = source_output.get("branch", "true")
                        if branch != source_handle:
                            return False

        return True


# 全局引擎实例
workflow_engine = WorkflowEngine()
