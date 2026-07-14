from pathlib import Path

import pytest

from voice_agent.config import _audio_device
from voice_agent.vision import image_to_data_url


def test_audio_device_parsing() -> None:
    assert _audio_device(None) is None
    assert _audio_device("") is None
    assert _audio_device("3") == 3
    assert _audio_device("MacBook Pro Microphone") == "MacBook Pro Microphone"


def test_image_to_data_url_rejects_unknown_type(tmp_path: Path) -> None:
    image = tmp_path / "image.txt"
    image.write_text("not an image", encoding="utf-8")

    with pytest.raises(ValueError, match="仅支持"):
        image_to_data_url(image)

