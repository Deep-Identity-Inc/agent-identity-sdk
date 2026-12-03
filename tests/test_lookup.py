import inspect
import logging
from pprint import pformat

from getai_sdk import async_lookup, lookup

logger = logging.getLogger(__name__)


def test_lookup():
    # result = lookup(asid="ASID-AGT-B2802184923F") # dev test
    result = lookup(asid="ASID-AGT-22D3C5D4A3E5")  # prod test
    logger.info("test_lookup_result: %s\n", pformat(result))


async def test_async_lookup():
    # coro = async_lookup(asid="ASID-AGT-B2802184923F") # dev test
    coro = async_lookup(asid="ASID-AGT-22D3C5D4A3E5")  # prod test

    logger.info("state: %s", inspect.getcoroutinestate(coro))
    logger.info("function: %s", coro.cr_code.co_name)
    assert coro.cr_frame is not None
    logger.info("arguments: %s", pformat(coro.cr_frame.f_locals))
    # {'asid': 'ASID-AGT-B2802184923F'}

    result = await coro

    logger.info("state: %s", inspect.getcoroutinestate(coro))
    logger.info("async_test_lookup_result:\n%s", pformat(result))
