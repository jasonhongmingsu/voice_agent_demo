from __future__ import annotations

import argparse
import asyncio
from contextlib import suppress
from pathlib import Path
from typing import Any

from agents.realtime import RealtimePlaybackTracker

from voice_agent.agent import build_runner
from voice_agent.audio import AudioPlayer, Microphone, describe_audio_devices
from voice_agent.config import PROJECT_ROOT, Settings
from voice_agent.context import AppContext
from voice_agent.restaurant_backend import RestaurantMockBackend
from voice_agent.telemetry import EventLog
from voice_agent.vision import image_to_data_url


class TranscriptPrinter:
    def __init__(self) -> None:
        self._last_text: dict[str, str] = {}

    def print_item(self, item: Any) -> None:
        item_id = getattr(item, "item_id", "unknown")
        if getattr(item, "type", None) == "function_call":
            rendered = f"工具 {item.name}({item.arguments})"
            role = "系统"
        else:
            role = {"user": "你", "assistant": "Agent", "system": "系统"}.get(
                getattr(item, "role", "system"), "系统"
            )
            parts: list[str] = []
            for content in getattr(item, "content", []):
                text = getattr(content, "transcript", None) or getattr(content, "text", None)
                if text:
                    parts.append(text)
            rendered = " ".join(parts).strip()

        if rendered and self._last_text.get(item_id) != rendered:
            print(f"\n{role}: {rendered}")
            self._last_text[item_id] = rendered


async def _microphone_sender(microphone: Microphone, session: Any) -> None:
    while True:
        chunk = await microphone.queue.get()
        await session.send_audio(chunk)


async def _send_one_shot(session: Any, text: str | None, image_path: Path | None) -> None:
    if image_path is None:
        await session.send_message(text or "你好，请用一句话介绍你自己。")
        return

    prompt = text or "请描述这张图片，并说明你观察到的关键信息。"
    message = {
        "type": "message",
        "role": "user",
        "content": [
            {"type": "input_text", "text": prompt},
            {"type": "input_image", "image_url": image_to_data_url(image_path), "detail": "high"},
        ],
    }
    await session.send_message(message)


async def _handle_approval(session: Any, event: Any, auto_approve: bool) -> None:
    tool_name = getattr(event.tool, "name", "unknown")
    print(f"\n待确认写操作：{tool_name} 参数={event.arguments}")
    if auto_approve:
        print("已按 --auto-approve 自动批准。")
        await session.approve_tool_call(event.call_id)
        return

    answer = await asyncio.to_thread(input, "允许执行？输入 y 批准，其它键拒绝：")
    if answer.strip().lower() in {"y", "yes"}:
        await session.approve_tool_call(event.call_id)
    else:
        await session.reject_tool_call(
            event.call_id,
            rejection_message="用户没有批准本次写操作。",
        )


async def run(args: argparse.Namespace) -> None:
    settings = Settings.load()
    event_log = EventLog(settings.log_dir)
    profile = args.tool_profile or settings.tool_profile
    context = AppContext(
        backend=RestaurantMockBackend.from_files(
            menu_path=settings.mock_menu_path,
            prompt_path=settings.prompt_path,
            fallback_path=PROJECT_ROOT / "data/mock_menu.example.json",
            menu_seed_text=settings.mock_menu_seed,
            prompt_seed_text=settings.prompt_seed,
        ),
        event_log=event_log,
    )
    runner = build_runner(settings, tool_profile=profile)
    tracker = RealtimePlaybackTracker()
    session = await runner.run(
        context=context,
        model_config={"api_key": settings.api_key, "playback_tracker": tracker},
    )

    player: AudioPlayer | None = None
    microphone: Microphone | None = None
    microphone_task: asyncio.Task[None] | None = None
    transcript = TranscriptPrinter()
    one_shot = args.text is not None or args.image is not None
    first_audio_items: set[str] = set()

    event_log.record(
        "session_started",
        model=settings.model,
        voice=settings.voice,
        tool_profile=profile,
        mode="one_shot" if one_shot else "microphone",
    )

    try:
        async with session:
            if not args.no_playback:
                player = AudioPlayer(
                    tracker=tracker,
                    sample_rate=settings.sample_rate,
                    device=settings.output_device,
                )
                player.start()

            if one_shot:
                await _send_one_shot(session, args.text, args.image)
            else:
                microphone = Microphone(
                    sample_rate=settings.sample_rate,
                    device=settings.input_device,
                )
                microphone.start()
                microphone_task = asyncio.create_task(_microphone_sender(microphone, session))
                print("实时会话已连接。请戴耳机后开始说话，按 Ctrl+C 结束。")

            async for event in session:
                if event.type == "audio":
                    if event.item_id not in first_audio_items:
                        first_audio_items.add(event.item_id)
                        event_log.record("first_audio_received", item_id=event.item_id)
                    if player is not None:
                        player.enqueue(event.audio.data, event.item_id, event.content_index)
                elif event.type == "audio_end":
                    event_log.record("audio_output_ended", item_id=event.item_id)
                elif event.type == "audio_interrupted":
                    if player is not None:
                        player.clear()
                    event_log.record("audio_interrupted", item_id=event.item_id)
                    print("\n[检测到打断，已清空待播放语音]")
                elif event.type == "history_added":
                    transcript.print_item(event.item)
                    event_log.record("history_added", item=event.item)
                elif event.type == "history_updated":
                    for item in event.history:
                        transcript.print_item(item)
                elif event.type == "tool_start":
                    event_log.record(
                        "tool_started",
                        tool=getattr(event.tool, "name", "unknown"),
                        arguments=event.arguments,
                    )
                    print(f"\n[调用工具] {getattr(event.tool, 'name', 'unknown')} {event.arguments}")
                elif event.type == "tool_end":
                    event_log.record(
                        "tool_ended",
                        tool=getattr(event.tool, "name", "unknown"),
                        arguments=event.arguments,
                        output=event.output,
                    )
                    print(f"\n[工具结果] {event.output}")
                elif event.type == "tool_approval_required":
                    event_log.record(
                        "tool_approval_required",
                        tool=getattr(event.tool, "name", "unknown"),
                        call_id=event.call_id,
                        arguments=event.arguments,
                    )
                    await _handle_approval(session, event, args.auto_approve)
                elif event.type == "error":
                    event_log.record("session_error", error=event.error)
                    print(f"\n[错误] {event.error}")
                elif event.type == "agent_end" and one_shot:
                    break
    finally:
        if microphone_task is not None:
            microphone_task.cancel()
            with suppress(asyncio.CancelledError):
                await microphone_task
        if microphone is not None:
            microphone.stop()
            event_log.record(
                "microphone_stopped",
                dropped_chunks=microphone.dropped_chunks,
                status=microphone.last_status,
            )
        if player is not None:
            player.stop()
            event_log.record("player_stopped", status=player.last_status)
        event_log.record("session_ended")
        print(f"\n本地事件日志：{event_log.path}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="OpenAI 端到端 Realtime 语音 Agent 实验"
    )
    parser.add_argument("--text", help="发送一条文本并在单轮结束后退出")
    parser.add_argument("--image", type=Path, help="给单轮消息附加一张本地图片")
    parser.add_argument(
        "--tool-profile",
        choices=["company", "optimized"],
        help="company 复刻截图；optimized 使用修正后的工具定义",
    )
    parser.add_argument(
        "--no-playback",
        action="store_true",
        help="接收模型音频但不通过扬声器播放",
    )
    parser.add_argument(
        "--auto-approve",
        action="store_true",
        help="自动批准模拟写工具，仅限测试环境",
    )
    parser.add_argument(
        "--list-devices",
        action="store_true",
        help="列出本机音频设备后退出",
    )
    return parser


def main() -> None:
    args = build_parser().parse_args()
    if args.list_devices:
        print(describe_audio_devices())
        return
    try:
        asyncio.run(run(args))
    except KeyboardInterrupt:
        print("\n会话已由用户结束。")
    except (ValueError, FileNotFoundError) as exc:
        raise SystemExit(str(exc)) from exc


if __name__ == "__main__":
    main()
