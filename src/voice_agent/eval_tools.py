from __future__ import annotations

import argparse
import asyncio
import json
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from voice_agent.agent import build_runner
from voice_agent.config import PROJECT_ROOT, Settings
from voice_agent.context import AppContext
from voice_agent.restaurant_backend import RestaurantMockBackend
from voice_agent.telemetry import EventLog
from voice_agent.tools import ToolProfile


def _normalized_string(value: str) -> str:
    return " ".join(value.casefold().split())


def matches_expected(expected: Any, actual: Any) -> bool:
    """Recursively checks that actual contains the expected subset."""
    if isinstance(expected, dict):
        return isinstance(actual, dict) and all(
            key in actual and matches_expected(value, actual[key])
            for key, value in expected.items()
        )
    if isinstance(expected, list):
        return isinstance(actual, list) and len(expected) == len(actual) and all(
            matches_expected(expected_item, actual_item)
            for expected_item, actual_item in zip(expected, actual, strict=True)
        )
    if isinstance(expected, str) and isinstance(actual, str):
        return _normalized_string(expected) == _normalized_string(actual)
    return expected == actual


def score_case(case: dict[str, Any], actual_calls: list[dict[str, Any]]) -> dict[str, Any]:
    expected_calls = case["expected_calls"]
    expected_names = [call["name"] for call in expected_calls]
    actual_names = [call["name"] for call in actual_calls]
    tool_selection_correct = actual_names == expected_names
    arguments_correct = len(expected_calls) == len(actual_calls) and all(
        expected["name"] == actual["name"]
        and matches_expected(expected.get("arguments", {}), actual.get("arguments", {}))
        for expected, actual in zip(expected_calls, actual_calls, strict=True)
    )
    return {
        "tool_selection_correct": tool_selection_correct,
        "arguments_correct": arguments_correct,
        "passed": tool_selection_correct and arguments_correct,
    }


async def _run_turn(
    session: Any,
    user_text: str,
    actual_calls: list[dict[str, Any]],
    *,
    timeout_seconds: float,
) -> None:
    async def consume() -> None:
        await session.send_message(user_text)
        async for event in session:
            if event.type == "tool_approval_required":
                await session.approve_tool_call(event.call_id)
            elif event.type == "tool_start":
                try:
                    arguments = json.loads(event.arguments)
                except json.JSONDecodeError:
                    arguments = {"_raw": event.arguments}
                actual_calls.append(
                    {
                        "name": getattr(event.tool, "name", "unknown"),
                        "arguments": arguments,
                    }
                )
            elif event.type == "error":
                raise RuntimeError(str(event.error))
            elif event.type == "agent_end":
                return

    await asyncio.wait_for(consume(), timeout=timeout_seconds)


async def run_case(
    settings: Settings,
    case: dict[str, Any],
    profile: ToolProfile,
    *,
    timeout_seconds: float,
) -> dict[str, Any]:
    event_log = EventLog(settings.log_dir)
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
    runner = build_runner(settings, tool_profile=profile, output_modalities=["text"])
    session = await runner.run(context=context, model_config={"api_key": settings.api_key})
    actual_calls: list[dict[str, Any]] = []
    started = time.perf_counter()
    error: str | None = None
    try:
        async with session:
            for turn in case["turns"]:
                await _run_turn(
                    session,
                    turn,
                    actual_calls,
                    timeout_seconds=timeout_seconds,
                )
    except Exception as exc:
        error = f"{type(exc).__name__}: {exc}"

    score = score_case(case, actual_calls)
    if error:
        score = {
            "tool_selection_correct": False,
            "arguments_correct": False,
            "passed": False,
        }
    return {
        "id": case["id"],
        "description": case["description"],
        "turns": case["turns"],
        "expected_calls": case["expected_calls"],
        "actual_calls": actual_calls,
        "elapsed_seconds": round(time.perf_counter() - started, 3),
        "error": error,
        **score,
    }


def summarize(profile: str, results: list[dict[str, Any]]) -> dict[str, Any]:
    count = len(results)
    if count == 0:
        return {"profile": profile, "cases": 0}
    selection = sum(result["tool_selection_correct"] for result in results)
    arguments = sum(result["arguments_correct"] for result in results)
    passed = sum(result["passed"] for result in results)
    return {
        "profile": profile,
        "cases": count,
        "tool_selection_accuracy": round(selection / count, 4),
        "argument_accuracy": round(arguments / count, 4),
        "case_pass_rate": round(passed / count, 4),
    }


async def run_evaluation(args: argparse.Namespace) -> Path:
    settings = Settings.load()
    cases = json.loads(args.cases.read_text(encoding="utf-8"))
    if args.limit is not None:
        cases = cases[: args.limit]
    profiles: list[ToolProfile] = (
        ["company", "optimized"] if args.profile == "both" else [args.profile]
    )

    report: dict[str, Any] = {
        "created_at": datetime.now().isoformat(),
        "model": settings.model,
        "cases_file": str(args.cases),
        "profiles": {},
    }
    for profile in profiles:
        profile_results = []
        print(f"\nTool profile: {profile}")
        for index, case in enumerate(cases, start=1):
            result = await run_case(
                settings,
                case,
                profile,
                timeout_seconds=args.timeout,
            )
            profile_results.append(result)
            marker = "PASS" if result["passed"] else "FAIL"
            print(f"[{index}/{len(cases)}] {marker} {case['id']}")
            if not result["passed"]:
                print(f"  expected: {result['expected_calls']}")
                print(f"  actual:   {result['actual_calls']}")
                if result["error"]:
                    print(f"  error:    {result['error']}")
        report["profiles"][profile] = {
            "summary": summarize(profile, profile_results),
            "results": profile_results,
        }

    output_dir = PROJECT_ROOT / "eval_results"
    output_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    output_path = output_dir / f"tool-eval-{stamp}.json"
    output_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return output_path


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Evaluate Realtime restaurant tool calling")
    parser.add_argument(
        "--profile",
        choices=["company", "optimized", "both"],
        default="optimized",
        help="Tool definition profile to evaluate",
    )
    parser.add_argument(
        "--cases",
        type=Path,
        default=PROJECT_ROOT / "evals/tool_cases.json",
        help="JSON evaluation cases",
    )
    parser.add_argument("--limit", type=int, help="Run only the first N cases")
    parser.add_argument("--timeout", type=float, default=45.0, help="Seconds allowed per turn")
    return parser


def main() -> None:
    args = build_parser().parse_args()
    report_path = asyncio.run(run_evaluation(args))
    print(f"\nReport: {report_path}")


if __name__ == "__main__":
    main()
