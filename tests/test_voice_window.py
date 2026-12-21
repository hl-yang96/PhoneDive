"""Opt-in, silent audio-to-Studio smoke test. No phone, speaker or API needed."""

import asyncio
import os
import queue
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import numpy as np

from phonedive.studio import Console
from phonedive.voice import BLOCK, RATE, wav_blocks


@unittest.skipUnless(
    os.getenv("PHONEDIVE_TEST_VOICE_WINDOW") == "1", "local voice + Chrome"
)
class VoiceWindow(unittest.IsolatedAsyncioTestCase):
    async def test_audio_interrupt_followup_and_exit(self):
        from playwright.async_api import async_playwright

        files = queue.Queue()

        def audio(cancel, finish):
            it = iter(())
            while not cancel.is_set():
                if not files.empty():
                    it = wav_blocks(files.get())
                yield next(it, np.zeros(BLOCK, "float32"))
                cancel.wait(BLOCK / RATE)

        async def wait_for(check):
            until = time.monotonic() + 15
            while not await page.evaluate(check):
                self.assertLess(time.monotonic(), until, check)
                await asyncio.sleep(0.05)

        async def monitor():
            console.ready = True
            await console.stop.wait()

        calls = []

        async def answer(query, *args):
            calls.append(query)
            if len(calls) == 1:
                await asyncio.Event().wait()
            return "测试结果", "已完成"

        with tempfile.TemporaryDirectory() as tmp:
            paths = []
            for i, phrase in enumerate(
                (
                    "请告诉我当前页面的电影叫什么名字",
                    "停止",
                    "再告诉我第二部电影叫什么",
                    "结束对话",
                )
            ):
                wav = Path(tmp) / f"{i}.wav"
                await asyncio.to_thread(
                    subprocess.run,
                    [
                        "say",
                        "-v",
                        "Tingting",
                        "-r",
                        "185",
                        "--data-format=LEI16@16000",
                        "-o",
                        str(wav),
                        phrase,
                    ],
                    check=True,
                )
                paths.append(wav)
            async with async_playwright() as pw:
                b = await pw.chromium.launch(channel="chrome", headless=True)
                page = await b.new_page(viewport={"width": 1160, "height": 890})
                video = Mock(error=None)
                video.wait.return_value = False
                console = Console(Mock(package="test.example"), video, page, "unused")
                console.api = True
                console.monitor = monitor
                console.execute = answer
                with patch("phonedive.voice.mic_blocks", audio):
                    runner = asyncio.create_task(console.serve())
                    try:
                        await page.locator("#live").click(timeout=5000)
                        await wait_for(
                            "document.getElementById('signal').textContent.includes('正在听')"
                        )
                        files.put(paths[0])
                        await wait_for(
                            "document.getElementById('status').textContent.includes('已提交')"
                        )
                        files.put(paths[1])
                        await wait_for(
                            "document.querySelector('#turns').innerText.includes('已打断')"
                        )
                        # The stop prefix cancels immediately. Wait for end of
                        # speech before starting a distinct new utterance.
                        await wait_for(
                            "!document.getElementById('signal').classList.contains('talking')"
                        )
                        for i in (0, 2):
                            files.put(paths[i])
                            await wait_for(
                                f"document.querySelectorAll('#turns details').length==={2 if i == 0 else 3}"
                            )
                        self.assertEqual(len(calls), 3)
                        self.assertIn("测试结果", calls[-1])
                        self.assertIn("第二部", calls[-1])
                        files.put(paths[3])
                        await wait_for("document.getElementById('signal').hidden")
                        self.assertEqual(
                            await page.locator("#result").text_content(), "测试结果"
                        )
                        self.assertTrue(await page.locator("#go").is_enabled())
                    finally:
                        console.stop.set()
                        await runner
                        await b.close()
