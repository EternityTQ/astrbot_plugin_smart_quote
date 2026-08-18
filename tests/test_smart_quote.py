import unittest
from types import SimpleNamespace
from unittest.mock import patch

from astrbot.api.event import MessageEventResult, ResultContentType
import astrbot.api.message_components as Comp
from astrbot.core.pipeline.respond.stage import RespondStage

from main import SmartQuotePlugin


class FakeDecoratingEvent:
    def __init__(self, chain, message_id="message-123", mode=None, content_type=None):
        self._result = MessageEventResult(chain=list(chain))
        if content_type is not None:
            self._result.result_content_type = content_type
        self.message_obj = SimpleNamespace(message_id=message_id)
        self._extras = {}
        if mode is not None:
            self._extras["smart_quote_mode"] = mode

    def get_result(self):
        return self._result

    def get_extra(self, key=None, default=None):
        if key is None:
            return self._extras
        return self._extras.get(key, default)


class EmptyDecoratingEvent:
    def get_result(self):
        return None


class SmartQuoteTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.plugin = object.__new__(SmartQuotePlugin)

    async def test_auto_adds_reply_before_unchanged_components(self):
        image = Comp.Image(file="image.png")
        plain = Comp.Plain("hello")
        event = FakeDecoratingEvent([image, plain])

        await self.plugin.add_smart_quote(event)

        self.assertEqual(len(event.get_result().chain), 3)
        self.assertIsInstance(event.get_result().chain[0], Comp.Reply)
        self.assertEqual(event.get_result().chain[0].id, "message-123")
        self.assertIs(event.get_result().chain[1], image)
        self.assertIs(event.get_result().chain[2], plain)

    async def test_none_does_not_add_reply(self):
        event = FakeDecoratingEvent([Comp.Plain("echo")], mode="none")
        await self.plugin.add_smart_quote(event)
        self.assertEqual(
            [type(item) for item in event.get_result().chain],
            [Comp.Plain],
        )

    async def test_reply_mode_adds_reply(self):
        event = FakeDecoratingEvent([Comp.Plain("forced")], mode="reply")
        await self.plugin.add_smart_quote(event)
        self.assertIsInstance(event.get_result().chain[0], Comp.Reply)

    async def test_preserve_does_not_add_reply(self):
        event = FakeDecoratingEvent([Comp.Plain("keep")], mode="preserve")
        await self.plugin.add_smart_quote(event)
        self.assertEqual(len(event.get_result().chain), 1)

    async def test_existing_reply_is_not_duplicated(self):
        existing = Comp.Reply(id="existing")
        event = FakeDecoratingEvent([existing, Comp.Plain("test")])
        await self.plugin.add_smart_quote(event)
        replies = [
            item
            for item in event.get_result().chain
            if isinstance(item, Comp.Reply)
        ]
        self.assertEqual(replies, [existing])

    async def test_empty_chain_is_ignored(self):
        event = FakeDecoratingEvent([])
        await self.plugin.add_smart_quote(event)
        self.assertEqual(event.get_result().chain, [])

    async def test_missing_result_is_ignored(self):
        await self.plugin.add_smart_quote(EmptyDecoratingEvent())

    async def test_missing_message_id_is_ignored(self):
        event = FakeDecoratingEvent([Comp.Plain("test")], message_id=None)
        await self.plugin.add_smart_quote(event)
        self.assertEqual(len(event.get_result().chain), 1)

    async def test_streaming_finish_is_ignored(self):
        event = FakeDecoratingEvent(
            [Comp.Plain("stream")],
            content_type=ResultContentType.STREAMING_FINISH,
        )
        await self.plugin.add_smart_quote(event)
        self.assertEqual(len(event.get_result().chain), 1)

    def test_reply_uses_onebot_v11_serialization(self):
        self.assertEqual(
            Comp.Reply(id="message-123").toDict(),
            {"type": "reply", "data": {"id": "message-123"}},
        )


class FakeRespondEvent:
    def __init__(self, result):
        self._result = result
        self._extras = {}
        self.sent = []

    def get_result(self):
        return self._result

    def clear_result(self):
        self._result = None

    def get_extra(self, key=None, default=None):
        if key is None:
            return self._extras
        return self._extras.get(key, default)

    def set_extra(self, key, value):
        self._extras[key] = value

    def get_platform_name(self):
        return "aiocqhttp"

    def get_sender_name(self):
        return "tester"

    def get_sender_id(self):
        return "42"

    def _outline_chain(self, chain):
        return repr(chain)

    async def send(self, chain):
        self.sent.append(chain)


class NativeSegmentedReplyTests(unittest.IsolatedAsyncioTestCase):
    async def test_reply_only_follows_first_of_three_native_segments(self):
        result = MessageEventResult(
            chain=[
                Comp.Plain("segment_1"),
                Comp.Plain("segment_2"),
                Comp.Plain("segment_3"),
            ]
        )
        event = FakeRespondEvent(result)
        event.message_obj = SimpleNamespace(message_id="message-123")
        plugin = object.__new__(SmartQuotePlugin)

        await plugin.add_smart_quote(event)

        self.assertEqual(
            [type(item) for item in result.chain],
            [Comp.Reply, Comp.Plain, Comp.Plain, Comp.Plain],
        )

        stage = RespondStage()
        stage.enable_seg = True
        stage.only_llm_result = False
        stage.interval_method = "random"
        stage.interval = [0.0, 0.0]
        stage.platform_settings = {}

        async def no_sleep(_):
            return None

        async def no_after_send_hook(*_args, **_kwargs):
            return False

        with (
            patch("astrbot.core.pipeline.respond.stage.asyncio.sleep", no_sleep),
            patch(
                "astrbot.core.pipeline.respond.stage.call_event_hook",
                no_after_send_hook,
            ),
        ):
            await stage.process(event)

        self.assertEqual(len(event.sent), 3)
        self.assertEqual(
            [type(item) for item in event.sent[0].chain],
            [Comp.Reply, Comp.Plain],
        )
        self.assertEqual(event.sent[0].chain[0].id, "message-123")
        self.assertEqual(event.sent[0].chain[1].text, "segment_1")
        self.assertEqual(
            [[type(item) for item in sent.chain] for sent in event.sent[1:]],
            [[Comp.Plain], [Comp.Plain]],
        )
        self.assertEqual(
            [event.sent[1].chain[0].text, event.sent[2].chain[0].text],
            ["segment_2", "segment_3"],
        )
        self.assertFalse(
            any(
                isinstance(item, Comp.Reply)
                for sent in event.sent[1:]
                for item in sent.chain
            )
        )


if __name__ == "__main__":
    unittest.main()
