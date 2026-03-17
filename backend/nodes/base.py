"""节点基类"""
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass
class NodeResult:
    success: bool = True
    output: Any = None
    error: str = ""

    def to_dict(self) -> dict:
        return {"success": self.success, "output": self.output, "error": self.error}


class BaseNode(ABC):
    """所有节点的基类"""

    node_type: str = "base"
    label: str = "基础节点"
    description: str = ""

    def __init__(self, node_id: str, config: dict):
        self.node_id = node_id
        self.config = config

    def resolve_variables(self, text: str, context: dict) -> str:
        """替换文本中的变量引用 {{node_id.output}} 或 {{input.xxx}}"""
        if not isinstance(text, str):
            return text
        import re
        def replacer(match):
            var_path = match.group(1).strip()
            parts = var_path.split(".")
            obj = context
            for part in parts:
                if isinstance(obj, dict):
                    obj = obj.get(part, match.group(0))
                else:
                    return match.group(0)
            if isinstance(obj, (dict, list)):
                import json
                return json.dumps(obj, ensure_ascii=False)
            return str(obj)
        return re.sub(r"\{\{(.+?)\}\}", replacer, text)

    @abstractmethod
    async def execute(self, context: dict) -> NodeResult:
        """执行节点，context包含上游节点的输出"""
        pass
