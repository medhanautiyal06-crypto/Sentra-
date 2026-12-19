"""The only place that drives the state machine with real time.

Every TICK_SECONDS it asks the service to fire due timers (timeouts,
late-accept waits, arrivals) and broadcasts whatever changed.
"""
import asyncio
import logging

TICK_SECONDS = 0.5
log = logging.getLogger(__name__)


async def run_ticks(service, manager) -> None:
    while True:
        try:
            messages = service.tick()
            if messages:
                await manager.broadcast(messages)
        except Exception:  # keep the loop alive; one bad case must not stop all timers
            log.exception("tick failed")
        await asyncio.sleep(TICK_SECONDS)
