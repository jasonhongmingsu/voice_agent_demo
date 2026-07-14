from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _env_bool(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _audio_device(value: str | None) -> int | str | None:
    if value is None or not value.strip():
        return None
    value = value.strip()
    try:
        return int(value)
    except ValueError:
        return value


def _project_path(value: str) -> Path:
    path = Path(value).expanduser()
    return path if path.is_absolute() else PROJECT_ROOT / path


@dataclass(frozen=True, slots=True)
class Settings:
    api_key: str
    model: str
    voice: str
    prompt_path: Path
    log_dir: Path
    conversation_db_path: Path
    input_device: int | str | None
    output_device: int | str | None
    sample_rate: int
    tracing_disabled: bool
    tool_profile: str

    @classmethod
    def load(cls, *, require_api_key: bool = True) -> "Settings":
        load_dotenv(PROJECT_ROOT / ".env")
        api_key = os.getenv("OPENAI_API_KEY", "").strip()
        if require_api_key and not api_key:
            raise ValueError(
                "没有找到 OPENAI_API_KEY。请复制 .env.example 为 .env，并只在本机填写 Key。"
            )

        prompt_path = _project_path(
            os.getenv("AGENT_PROMPT_FILE", "prompts/company_agent.txt")
        )
        if not prompt_path.is_file():
            raise FileNotFoundError(f"提示词文件不存在：{prompt_path}")

        return cls(
            api_key=api_key,
            model=os.getenv("OPENAI_REALTIME_MODEL", "gpt-realtime-2.1").strip(),
            voice=os.getenv("OPENAI_REALTIME_VOICE", "ash").strip(),
            prompt_path=prompt_path,
            log_dir=_project_path(os.getenv("REALTIME_LOG_DIR", "logs")),
            conversation_db_path=_project_path(
                os.getenv("CONVERSATION_DB_PATH", "data/conversations.sqlite3")
            ),
            input_device=_audio_device(os.getenv("INPUT_AUDIO_DEVICE")),
            output_device=_audio_device(os.getenv("OUTPUT_AUDIO_DEVICE")),
            sample_rate=int(os.getenv("AUDIO_SAMPLE_RATE", "24000")),
            tracing_disabled=_env_bool("REALTIME_TRACING_DISABLED", True),
            tool_profile=os.getenv("TOOL_PROFILE", "optimized").strip().lower(),
        )

    def read_prompt(self) -> str:
        prompt = self.prompt_path.read_text(encoding="utf-8").strip()
        if not prompt:
            raise ValueError(f"提示词文件是空的：{self.prompt_path}")
        return prompt
