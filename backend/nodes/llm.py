"""LLM 节点 - 调用大语言模型（OpenAI兼容格式）"""
from openai import AsyncOpenAI
from .base import BaseNode, NodeResult

# 预置模型配置
MODEL_PRESETS = {
    "deepseek": {
        "base_url": "https://api.deepseek.com/v1",
        "model": "deepseek-chat",
    },
    "qwen": {
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "model": "qwen-max",
    },
    "openai": {
        "base_url": "https://api.openai.com/v1",
        "model": "gpt-4o",
    },
}


class LLMNode(BaseNode):
    node_type = "llm"
    label = "大模型"
    description = "调用LLM进行文本生成/分析/总结"

    async def execute(self, context: dict) -> NodeResult:
        """
        config:
            provider: deepseek / qwen / openai / custom
            api_key: str
            base_url: str (custom only)
            model: str (optional override)
            system_prompt: str
            user_prompt: str (supports {{var}} references)
            temperature: float (default 0.7)
            max_tokens: int (default 2000)
        """
        try:
            provider = self.config.get("provider", "deepseek")
            api_key = self.config.get("api_key", "")

            # 如果节点没填key，从全局设置读取
            if not api_key:
                api_key = self._get_global_key(provider)

            if provider in MODEL_PRESETS:
                preset = MODEL_PRESETS[provider]
                base_url = self.config.get("base_url") or preset["base_url"]
                model = self.config.get("model") or preset["model"]
            else:
                base_url = self.config.get("base_url", "")
                model = self.config.get("model", "")

            if not api_key:
                return NodeResult(success=False, error="缺少 API Key（请在全局设置或节点中配置）")

            system_prompt = self.resolve_variables(
                self.config.get("system_prompt", "你是一个有用的助手。"), context
            )
            user_prompt = self.resolve_variables(
                self.config.get("user_prompt", ""), context
            )

            if not user_prompt:
                return NodeResult(success=False, error="缺少用户提示词")

            client = AsyncOpenAI(api_key=api_key, base_url=base_url)

            messages = []
            if system_prompt:
                messages.append({"role": "system", "content": system_prompt})
            messages.append({"role": "user", "content": user_prompt})

            response = await client.chat.completions.create(
                model=model,
                messages=messages,
                temperature=self.config.get("temperature", 0.7),
                max_tokens=self.config.get("max_tokens", 2000),
            )

            content = response.choices[0].message.content
            return NodeResult(
                success=True,
                output={
                    "text": content,
                    "model": model,
                    "usage": {
                        "prompt_tokens": response.usage.prompt_tokens,
                        "completion_tokens": response.usage.completion_tokens,
                    },
                },
            )

        except Exception as e:
            return NodeResult(success=False, error=str(e))

    @staticmethod
    def _get_global_key(provider: str) -> str:
        """从全局设置读取API Key"""
        try:
            from models import SessionLocal, Settings
            db = SessionLocal()
            key_name = f"apikey_{provider}"
            s = db.query(Settings).filter(Settings.key == key_name).first()
            db.close()
            return s.value if s else ""
        except Exception:
            return ""
