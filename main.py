"""AstrBot Smart Quote plugin.

The plugin only decides whether a ``Reply`` component should be present. It
deliberately leaves segmentation and delivery to AstrBot's native pipeline.
"""

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent, ResultContentType, filter
import astrbot.api.message_components as Comp
from astrbot.api.star import Context, Star, register


MODE_EXTRA_KEY = "smart_quote_mode"
SUPPORTED_MODES = {"auto", "reply", "none", "preserve"}


@register(
    "astrbot_plugin_smart_quote",
    "TQ",
    "智能引用回复：只为被动消息结果添加引用",
    "1.0.0",
)
class SmartQuotePlugin(Star):
    def __init__(self, context: Context):
        super().__init__(context)

    async def initialize(self) -> None:
        """Warn when AstrBot's own indiscriminate quote option is enabled."""
        try:
            config = self.context.get_config()
            native_quote = config.get("platform_settings", {}).get(
                "reply_with_quote", False
            )
            if native_quote:
                logger.warning(
                    "[SmartQuote] 检测到 AstrBot 原生 reply_with_quote 已开启。"
                    "请关闭该选项，否则原生逻辑仍可能为消息添加引用。"
                )
        except Exception as exc:
            # Configuration inspection is optional. Never prevent the plugin
            # from loading just because a future AstrBot version changes it.
            logger.debug("[SmartQuote] 无法读取原生引用配置：%s", exc)

    @filter.on_decorating_result()
    async def add_smart_quote(self, event: AstrMessageEvent) -> None:
        """Add at most one quote component to a non-streaming event result."""
        try:
            result = event.get_result()
            if result is None or not result.chain:
                return

            if result.result_content_type in {
                ResultContentType.STREAMING_RESULT,
                ResultContentType.STREAMING_FINISH,
            }:
                logger.debug("[SmartQuote] skip reply: streaming result")
                return

            if any(isinstance(component, Comp.Reply) for component in result.chain):
                logger.debug("[SmartQuote] existing Reply detected, preserve")
                return

            raw_mode = event.get_extra(MODE_EXTRA_KEY, "auto")
            mode = raw_mode.lower() if isinstance(raw_mode, str) else raw_mode
            if mode not in SUPPORTED_MODES:
                logger.warning(
                    "[SmartQuote] 未知 smart_quote_mode=%r，已跳过自动引用。",
                    raw_mode,
                )
                return
            if mode in {"none", "preserve"}:
                logger.debug("[SmartQuote] skip reply: mode=%s", mode)
                return

            message_obj = getattr(event, "message_obj", None)
            message_id = getattr(message_obj, "message_id", None)
            if not message_id:
                logger.debug("[SmartQuote] skip reply: message_id missing")
                return

            result.chain.insert(0, Comp.Reply(id=message_id))
            logger.debug("[SmartQuote] add reply: message_id=%s", message_id)
        except Exception:
            # Result decoration must be fail-open: a quote failure must never
            # make the actual response unsendable.
            logger.exception("[SmartQuote] 引用处理失败，已保留原消息结果。")

    async def terminate(self) -> None:
        pass
