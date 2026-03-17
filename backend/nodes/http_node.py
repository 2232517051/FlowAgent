"""HTTP 请求节点"""
import json
import httpx
from .base import BaseNode, NodeResult


class HTTPNode(BaseNode):
    node_type = "http"
    label = "HTTP请求"
    description = "发送HTTP请求（GET/POST/PUT/DELETE）"

    async def execute(self, context: dict) -> NodeResult:
        """
        config:
            method: GET / POST / PUT / DELETE
            url: str (supports {{var}})
            headers: dict
            body: dict or str (supports {{var}})
            timeout: int (default 30)
        """
        try:
            method = self.config.get("method", "GET").upper()
            url = self.resolve_variables(self.config.get("url", ""), context)
            timeout = self.config.get("timeout", 30)

            if not url:
                return NodeResult(success=False, error="缺少请求URL")

            headers = self.config.get("headers", {})
            if isinstance(headers, dict):
                headers = {
                    k: self.resolve_variables(v, context)
                    for k, v in headers.items()
                }

            body = self.config.get("body")
            if isinstance(body, str):
                body = self.resolve_variables(body, context)
                try:
                    body = json.loads(body)
                except (json.JSONDecodeError, TypeError):
                    pass
            elif isinstance(body, dict):
                body = {
                    k: self.resolve_variables(v, context) if isinstance(v, str) else v
                    for k, v in body.items()
                }

            async with httpx.AsyncClient(timeout=timeout) as client:
                if method in ("POST", "PUT", "PATCH"):
                    resp = await client.request(
                        method, url, headers=headers, json=body
                    )
                else:
                    resp = await client.request(method, url, headers=headers)

            # 尝试解析JSON
            try:
                resp_data = resp.json()
            except (json.JSONDecodeError, ValueError):
                resp_data = resp.text

            return NodeResult(
                success=resp.is_success,
                output={
                    "status_code": resp.status_code,
                    "data": resp_data,
                    "headers": dict(resp.headers),
                },
                error="" if resp.is_success else f"HTTP {resp.status_code}",
            )

        except Exception as e:
            return NodeResult(success=False, error=str(e))
