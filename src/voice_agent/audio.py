from __future__ import annotations

import asyncio
from collections import deque
from dataclasses import dataclass
from threading import Lock
from typing import Any

import sounddevice as sd
from agents.realtime import RealtimePlaybackTracker


SAMPLE_WIDTH_BYTES = 2


@dataclass(slots=True)
class _PlaybackChunk:
    data: bytes
    item_id: str
    content_index: int
    offset: int = 0


class AudioPlayer:
    """Callback-based PCM16 player that can discard queued audio on barge-in."""

    def __init__(
        self,
        *,
        tracker: RealtimePlaybackTracker,
        sample_rate: int,
        device: int | str | None,
        blocksize: int = 480,
    ) -> None:
        self._tracker = tracker
        self._sample_rate = sample_rate
        self._device = device
        self._blocksize = blocksize
        self._chunks: deque[_PlaybackChunk] = deque()
        self._lock = Lock()
        self._stream: sd.RawOutputStream | None = None
        self.last_status: str | None = None

    def start(self) -> None:
        self._stream = sd.RawOutputStream(
            samplerate=self._sample_rate,
            blocksize=self._blocksize,
            device=self._device,
            channels=1,
            dtype="int16",
            callback=self._callback,
        )
        self._stream.start()

    def enqueue(self, data: bytes, item_id: str, content_index: int) -> None:
        if not data:
            return
        with self._lock:
            self._chunks.append(
                _PlaybackChunk(data=data, item_id=item_id, content_index=content_index)
            )

    def clear(self) -> None:
        with self._lock:
            self._chunks.clear()

    def stop(self) -> None:
        self.clear()
        if self._stream is not None:
            self._stream.stop()
            self._stream.close()
            self._stream = None

    def _callback(self, outdata: Any, frames: int, time: Any, status: Any) -> None:
        del frames, time
        if status:
            self.last_status = str(status)

        target = memoryview(outdata).cast("B")
        target[:] = b"\x00" * len(target)
        cursor = 0

        with self._lock:
            while cursor < len(target) and self._chunks:
                chunk = self._chunks[0]
                remaining = len(chunk.data) - chunk.offset
                count = min(remaining, len(target) - cursor)
                played = chunk.data[chunk.offset : chunk.offset + count]
                target[cursor : cursor + count] = played
                self._tracker.on_play_bytes(chunk.item_id, chunk.content_index, played)
                chunk.offset += count
                cursor += count
                if chunk.offset >= len(chunk.data):
                    self._chunks.popleft()


class Microphone:
    """Streams mono PCM16 microphone chunks into an asyncio queue."""

    def __init__(
        self,
        *,
        sample_rate: int,
        device: int | str | None,
        blocksize: int = 480,
        queue_size: int = 100,
    ) -> None:
        self._sample_rate = sample_rate
        self._device = device
        self._blocksize = blocksize
        self._queue: asyncio.Queue[bytes] = asyncio.Queue(maxsize=queue_size)
        self._loop: asyncio.AbstractEventLoop | None = None
        self._stream: sd.RawInputStream | None = None
        self.last_status: str | None = None
        self.dropped_chunks = 0

    @property
    def queue(self) -> asyncio.Queue[bytes]:
        return self._queue

    def start(self) -> None:
        self._loop = asyncio.get_running_loop()
        self._stream = sd.RawInputStream(
            samplerate=self._sample_rate,
            blocksize=self._blocksize,
            device=self._device,
            channels=1,
            dtype="int16",
            callback=self._callback,
        )
        self._stream.start()

    def stop(self) -> None:
        if self._stream is not None:
            self._stream.stop()
            self._stream.close()
            self._stream = None

    def _callback(self, indata: Any, frames: int, time: Any, status: Any) -> None:
        del frames, time
        if status:
            self.last_status = str(status)
        if self._loop is not None:
            self._loop.call_soon_threadsafe(self._put_nowait, bytes(indata))

    def _put_nowait(self, data: bytes) -> None:
        try:
            self._queue.put_nowait(data)
        except asyncio.QueueFull:
            self.dropped_chunks += 1


def describe_audio_devices() -> str:
    return str(sd.query_devices())

