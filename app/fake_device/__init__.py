"""Fake-device package for the M1 lifecycle scenarios."""

from .client import (
    DEFAULT_STATE_FILE,
    FakeDeviceClient,
    FakeDeviceState,
    parse_robotfile_file,
    run_offline_scenario,
)
from .guard import BrokerGuardError, check_broker_target

__all__ = [
    "BrokerGuardError",
    "DEFAULT_STATE_FILE",
    "FakeDeviceClient",
    "FakeDeviceState",
    "check_broker_target",
    "parse_robotfile_file",
    "run_offline_scenario",
]
