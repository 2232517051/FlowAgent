"""模板节点 - 文本拼接/格式化"""
from .base import BaseNode, NodeResult


class TemplateNode(BaseNode):
    node_type = "template"
    label = "文本模板"
    description = "使用模板拼接文本，支持变量替换"

    async def execute(self, context: dict) -> NodeResult:
        """
        config:
            template: str - 模板文本，支持 {{var}} 引用
        """
        template = self.config.get("template", "")
        if not template:
            return NodeResult(success=False, error="缺少模板文本")

        try:
            result = self.resolve_variables(template, context)
            return NodeResult(success=True, output={"text": result})
        except Exception as e:
            return NodeResult(success=False, error=str(e))
