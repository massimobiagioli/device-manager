"""Safety guard for the fake-device broker target."""

from __future__ import annotations

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


class BrokerGuardError(RuntimeError):
    """The fake-device refused a broker target that is not explicitly test."""


def check_broker_target(
    *,
    host: str,
    port: int,
    username: str,
    password: str,
    vhost: str = "/",
    allow_test_broker: bool = False,
) -> None:
    """Refuse non-test targets unless explicit test flag and test credentials are used.

    The guard protects the production fleet from accidental fake enrollments. A
    dedicated test broker/vhost/user must contain ``test`` in its host, vhost or
    username; localhost is treated as non-production for local development.
    """
    if not allow_test_broker:
        raise BrokerGuardError(
            "Refusing to connect to a broker without --allow-test-broker. "
            "Use a dedicated test broker/vhost and non-production credentials."
        )
    if not username:
        raise BrokerGuardError(
            "Enrollment username is required in the environment "
            "(FAKE_DEVICE_MQTT_USERNAME or TEST_MQTT_USERNAME)."
        )
    if not password and host.lower() not in LOCAL_HOSTS:
        raise BrokerGuardError(
            "Enrollment password is required in the environment "
            "(FAKE_DEVICE_MQTT_PASSWORD or TEST_MQTT_PASSWORD); secrets never go in the repo."
        )

    host_l = host.lower()
    username_l = username.lower()
    if (
        username_l in {"device-manager", "magicbox", "dm-prod"}
        or "prod" in username_l
        or "prod" in (vhost or "").lower()
    ):
        raise BrokerGuardError("Refusing a production-marked broker credential or vhost")
    # The spike documented fixed test-only users (dm-enroll/dm-test-device); any
    # other non-local credential/vhost must carry an explicit 'test' marker.
    test_user_marker = username_l in {"dm-enroll", "dm-test-device"}
    non_production = (
        host_l in LOCAL_HOSTS
        or "test" in host_l
        or "test" in username_l
        or "test" in (vhost or "").lower()
        or test_user_marker
    )
    if not non_production:
        raise BrokerGuardError(
            "Refusing a production-looking broker/credential combination: use a dedicated "
            "test host/vhost/username (containing 'test') or localhost."
        )
    if port <= 0 or port > 65535:
        raise BrokerGuardError("Invalid broker port")
