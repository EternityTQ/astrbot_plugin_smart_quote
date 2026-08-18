# AstrBot Smart Quote

Smart Quote 在消息发送前判断是否需要加入 `Reply`，解决 AstrBot 原生“引用回复”无法区分正常被动回复、复读和主动消息的问题。

插件兼容 AstrBot 4.27.3，主要面向 aiocqhttp / OneBot v11 / QQ。它只管理引用组件，不接管消息发送，不调用 `stop_event()`，也不自行实现分段、延时或逐段调度。

## 安装前必须做

在 AstrBot 中关闭：

```text
平台设置 → 引用回复 / reply_with_quote
```

Smart Quote 的 hook 早于 AstrBot 原生 `reply_with_quote` 运行，因而无法删除原生逻辑稍后才插入的 `Reply`。插件启动时若能读到该选项已开启，会输出警告。

## 默认行为

没有设置 `smart_quote_mode` 时视为 `auto`：普通 LLM 对话、@BOT/唤醒后的回答，以及通过正常 event result 返回内容的插件响应，都会引用当前触发消息。

支持四种逐事件模式：

| 模式 | 行为 |
| --- | --- |
| `auto` | 默认；引用当前触发消息 |
| `reply` | 强制引用当前触发消息 |
| `none` | 不自动添加引用 |
| `preserve` | 不自动添加引用，只保留消息链中已有的 `Reply` |

无论模式为何，消息链中已有 `Reply` 时都不会插入第二个引用。

### 其他插件如何禁止引用

复读或伪主动响应应在产出 result 前标记当前事件：

```python
event.set_extra("smart_quote_mode", "none")
yield event.plain_result(text)
```

### 如何强制引用

```python
event.set_extra("smart_quote_mode", "reply")
yield event.plain_result(text)
```

### 主动消息

官方主动发送接口不经过当前事件的 result 装饰流程，无需 Smart Quote 处理：

```python
await self.context.send_message(umo, chain)
```

不要为了主动消息 monkey patch `Context.send_message()`。

## 原生分段回复兼容性

Smart Quote 不实现分段。AstrBot 4.27.3 的 `ResultDecorateStage` 会在本插件的 `on_decorating_result` hook 之后拆分 `Plain`；`RespondStage` 随后把 `Reply` / `At` 提取到 `header_comps`，只在第一次有效发送时附加它们并立即清空。因此三段回复会自然发送为：

```text
send #1: [Reply(message_id), Plain(segment_1)]
send #2: [Plain(segment_2)]
send #3: [Plain(segment_3)]
```

第二、第三段不会重复携带 `Reply`。

## 流式输出

AstrBot 4.27.3 不会对 `STREAMING_RESULT` 调用该 hook，并且明确提示发送前 hook 在流式完成阶段可能不能正确工作。Smart Quote 因此显式跳过流式结果，不使用不稳定的补丁或调度技巧。

## 实现依据（AstrBot 4.27.3）

- `astrbot/__init__.py`：本地版本为 `4.27.3`。
- `astrbot/core/pipeline/result_decorate/stage.py`：确认 hook 时机、原生引用插入位置、文本分段和流式分支。
- `astrbot/core/pipeline/respond/stage.py`：确认 `header_comps` 只跟随第一段发送。
- `astrbot/core/message/components.py`：确认 `Reply(id=...)` 构造及 OneBot v11 字典序列化。
- `astrbot/core/message/message_event_result.py`：确认 result 为 `MessageEventResult`，`chain` 为组件列表。
- `astrbot/core/platform/astr_message_event.py`：确认 `get_result()`、`set_extra()`、`get_extra()` API。
- `astrbot/core/platform/sources/aiocqhttp/aiocqhttp_message_event.py`：确认组件经 `toDict()` 序列化后交给 OneBot v11。

原生 `reply_with_quote` 在装饰阶段只依据平台配置和最终消息组件类型，直接引用 `event.message_obj.message_id`；它没有“这条 result 是复读还是主动语义”的逐事件信号，所以经事件 result 返回的复读/伪主动消息也可能错误引用触发它的锚点消息。Smart Quote 用 `smart_quote_mode` 补上了这个逐事件控制协议。

## 测试

测试使用 Python 标准库 `unittest`，并直接调用已安装 AstrBot 的真实 `RespondStage`：

```powershell
$env:ASTRBOT_ROOT = "$env:TEMP\astrbot-smart-quote-test"
$env:PYTHONPATH = "D:\AstrBot\backend\app"
D:\AstrBot\backend\python\python.exe -m unittest discover -s tests -v
```
