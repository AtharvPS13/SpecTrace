"""PLE WebSocket entry point."""

import taskbridge


async def solve(session: taskbridge.Session) -> str:
    # Accept connections before initializing document or provider dependencies.
    import asyncio

    from harness.controller import run_task

    work = asyncio.create_task(run_task(session))
    stop = asyncio.create_task(session.cancelled.wait())
    try:
        await asyncio.wait((work, stop), return_when=asyncio.FIRST_COMPLETED)
        if stop.done():
            return (
                session.final_message
                or "The task was cancelled before a deliverable was verified."
            )
        return await work
    except taskbridge.Cancelled:
        return session.final_message
    finally:
        stop.cancel()
        work.cancel()
        await asyncio.gather(work, stop, return_exceptions=True)


if __name__ == "__main__":
    taskbridge.run(solve)
