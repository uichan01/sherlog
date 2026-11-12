"""Run with the bundled Win7 Python to check timeout and shutdown semantics."""
import asyncio
import unittest

from api.catalog_runner import CatalogRunner


class Win7AsyncTests(unittest.IsolatedAsyncioTestCase):
    async def test_timeout_removes_its_cancellation(self):
        task = asyncio.current_task()
        with self.assertRaises(TimeoutError):
            async with asyncio.timeout(0):
                await asyncio.Event().wait()
        self.assertEqual(task.cancelling(), 0)
        await asyncio.sleep(0)

    async def test_external_cancel_during_timeout_cleanup_is_preserved(self):
        cleaning = asyncio.Event()

        async def run():
            async with asyncio.timeout(0):
                try:
                    await asyncio.Event().wait()
                finally:
                    cleaning.set()
                    await asyncio.Event().wait()

        task = asyncio.create_task(run())
        await asyncio.wait_for(cleaning.wait(), 5)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertEqual(task.cancelling(), 1)

    async def test_catalog_close_drains_an_already_cancelled_task(self):
        runner = CatalogRunner()
        started = asyncio.Event()
        cleaning = asyncio.Event()
        release = asyncio.Event()
        stopped = asyncio.Event()

        async def run():
            started.set()
            try:
                await asyncio.Event().wait()
            finally:
                cleaning.set()
                await release.wait()
                stopped.set()

        task = asyncio.create_task(run())
        runner.tasks.add(task)
        await asyncio.wait_for(started.wait(), 5)
        task.cancel()
        await asyncio.wait_for(cleaning.wait(), 5)
        closing = asyncio.create_task(runner.close())
        await asyncio.sleep(0)
        release.set()
        await asyncio.wait_for(closing, 5)
        self.assertTrue(stopped.is_set())
        self.assertEqual(task.cancelling(), 1)


if __name__ == '__main__':
    unittest.main()
