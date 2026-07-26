from __future__ import annotations

import os
from dataclasses import dataclass, field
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
    api_key: str = field(repr=False)
    model: str
    voice: str
    prompt_path: Path
    prompt_seed: str = field(repr=False)
    mock_menu_path: Path
    mock_menu_seed: str = field(repr=False)
    log_dir: Path
    conversation_db_path: Path
    input_device: int | str | None
    output_device: int | str | None
    sample_rate: int
    tracing_disabled: bool
    tool_profile: str
    web_username: str
    web_password: str = field(repr=False)
    web_session_secret: str = field(repr=False)
    web_session_ttl_seconds: int
    web_cookie_secure: str

    @classmethod
    def load(cls, *, require_api_key: bool = True) -> "Settings":
        load_dotenv(PROJECT_ROOT / ".env")
        load_dotenv(PROJECT_ROOT / ".env.auth")
        api_key = os.getenv("OPENAI_API_KEY", "").strip()
        if require_api_key and not api_key:
            raise ValueError(
                "没有找到 OPENAI_API_KEY。请复制 .env.example 为 .env，并只在本机填写 Key。"
            )

        prompt_path = _project_path(
            os.getenv("AGENT_PROMPT_FILE", "prompts/company_agent.txt")
        )
        prompt_seed = os.getenv("AGENT_PROMPT_TEXT", "").strip()
        if not prompt_path.is_file() and prompt_seed:
            prompt_path.parent.mkdir(parents=True, exist_ok=True)
            prompt_path.write_text(f"{prompt_seed}\n", encoding="utf-8")
        if not prompt_path.is_file():
            raise FileNotFoundError(f"提示词文件不存在：{prompt_path}")

        cookie_secure = os.getenv("WEB_COOKIE_SECURE", "auto").strip().lower()
        if cookie_secure not in {"auto", "true", "false"}:
            raise ValueError("WEB_COOKIE_SECURE 只能是 auto、true 或 false")

        session_ttl_seconds = int(os.getenv("WEB_SESSION_TTL_SECONDS", "43200"))
        if not 300 <= session_ttl_seconds <= 2_592_000:
            raise ValueError("WEB_SESSION_TTL_SECONDS 必须在 300 到 2592000 之间")

        return cls(
            api_key=api_key,
            model=os.getenv("OPENAI_REALTIME_MODEL", "gpt-realtime-2.1").strip(),
            voice=os.getenv("OPENAI_REALTIME_VOICE", "ash").strip(),
            prompt_path=prompt_path,
            prompt_seed=prompt_seed,
            mock_menu_path=_project_path(
                os.getenv("MOCK_MENU_FILE", "data/mock_menu.json")
            ),
            mock_menu_seed=os.getenv("MOCK_MENU_TEXT", "").strip(),
            log_dir=_project_path(os.getenv("REALTIME_LOG_DIR", "logs")),
            conversation_db_path=_project_path(
                os.getenv("CONVERSATION_DB_PATH", "data/conversations.sqlite3")
            ),
            input_device=_audio_device(os.getenv("INPUT_AUDIO_DEVICE")),
            output_device=_audio_device(os.getenv("OUTPUT_AUDIO_DEVICE")),
            sample_rate=int(os.getenv("AUDIO_SAMPLE_RATE", "24000")),
            tracing_disabled=_env_bool("REALTIME_TRACING_DISABLED", True),
            tool_profile=os.getenv("TOOL_PROFILE", "optimized").strip().lower(),
            web_username=os.getenv("WEB_USERNAME", "").strip(),
            web_password=os.getenv("WEB_PASSWORD", ""),
            web_session_secret=os.getenv("WEB_SESSION_SECRET", "").strip(),
            web_session_ttl_seconds=session_ttl_seconds,
            web_cookie_secure=cookie_secure,
        )

    def read_prompt(self) -> str:
        prompt = self.prompt_path.read_text(encoding="utf-8").strip()
        if not prompt:
            raise ValueError(f"提示词文件是空的：{self.prompt_path}")
        return prompt
