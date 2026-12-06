"""Offline shutdown tests. No Dexcom or Skylight API calls."""

import asyncio
import signal
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from shutdown import shutdown_signals, wait_for_shutdown


class TestShutdown(unittest.IsolatedAsyncioTestCase):
    async def test_poll_delay_expires(self):
        event = asyncio.Event()
        self.assertFalse(await wait_for_shutdown(event, 0.01))
        self.assertFalse(event.is_set())

    async def test_already_requested(self):
        event = asyncio.Event()
        event.set()
        self.assertTrue(await wait_for_shutdown(event, 3600))

    async def test_interrupts_poll_sleep(self):
        event = asyncio.Event()
        task = asyncio.create_task(wait_for_shutdown(event, 3600))
        await asyncio.sleep(0)
        event.set()
        self.assertTrue(await asyncio.wait_for(task, timeout=1))

    async def test_zero_delay(self):
        event = asyncio.Event()
        self.assertFalse(await wait_for_shutdown(event, 0))
        event.set()
        self.assertTrue(await wait_for_shutdown(event, 0))

    async def test_handlers_installed_and_restored(self):
        event = asyncio.Event()
        previous = {signal.SIGINT: signal.default_int_handler,
                    signal.SIGTERM: signal.SIG_DFL}
        with patch('shutdown.signal.signal', side_effect=previous.get) as install:
            async with shutdown_signals(event):
                self.assertEqual(install.call_count, 2)
                self.assertEqual([c.args[0] for c in install.call_args_list],
                                 [signal.SIGINT, signal.SIGTERM])
                handler = install.call_args_list[0].args[1]
                handler(signal.SIGINT, None)
                await asyncio.sleep(0)
                self.assertTrue(event.is_set())
            self.assertEqual(install.call_count, 4)
            install.assert_any_call(signal.SIGINT, signal.default_int_handler)
            install.assert_any_call(signal.SIGTERM, signal.SIG_DFL)

    async def test_handlers_restored_after_exception(self):
        event = asyncio.Event()
        with patch('shutdown.signal.signal', return_value=signal.SIG_DFL) as install:
            with self.assertRaisesRegex(RuntimeError, 'test failure'):
                async with shutdown_signals(event):
                    raise RuntimeError('test failure')
            self.assertEqual(install.call_count, 4)
            install.assert_any_call(signal.SIGINT, signal.SIG_DFL)
            install.assert_any_call(signal.SIGTERM, signal.SIG_DFL)

    async def test_in_progress_work_not_cancelled(self):
        event = asyncio.Event()
        with patch('shutdown.signal.signal', return_value=signal.SIG_DFL) as install:
            async with shutdown_signals(event):
                handler = install.call_args_list[1].args[1]
                handler(signal.SIGTERM, None)
                # An in-progress operation is allowed to complete.
                await asyncio.sleep(0)
                self.assertTrue(event.is_set())
                self.assertTrue(await wait_for_shutdown(event, 3600))


class TestRealSignals(unittest.TestCase):
    def test_sigint_and_sigterm_in_child_process(self):
        # A regression in signal handling cannot terminate the test runner.
        script = '''
import asyncio
import signal
import sys
from shutdown import shutdown_signals, wait_for_shutdown

async def main():
    event = asyncio.Event()
    async with shutdown_signals(event):
        asyncio.get_running_loop().call_soon(
            signal.raise_signal, getattr(signal, sys.argv[1])
        )
        assert await wait_for_shutdown(event, 2)
    print("Graceful shutdown")

asyncio.run(main())
'''
        # Find the application module even after tests are moved to tests/unit.
        import shutdown
        root = Path(shutdown.__file__).resolve().parent
        for name in ('SIGINT', 'SIGTERM'):
            with self.subTest(signal=name):
                result = subprocess.run(
                    [sys.executable, '-c', script, name],
                    cwd=root, capture_output=True, text=True, timeout=10
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn('Graceful shutdown', result.stdout)


if __name__ == '__main__':
    unittest.main(verbosity=2)
