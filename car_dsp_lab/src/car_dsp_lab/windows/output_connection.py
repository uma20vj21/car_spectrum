"""Follow device reconnections and format changes without stale filters."""

import logging
from car_dsp_lab.models.windows_output import SetupRequired

LOGGER = logging.getLogger(__name__)


def refresh_output(session, monitor, read_endpoint, validate_endpoint):
    try:
        endpoint = read_endpoint()
    except SetupRequired:
        raise
    except (OSError, RuntimeError) as error:
        if session.connection_state != "waiting":
            session.store.disable()
            monitor.close()
            session.applied_generation = -1
            session.report("waiting", "出力機器の接続を待っています…")
            LOGGER.info("Waiting for playback device: %s", error)
        session.connection_state = "waiting"
        return False
    changed = endpoint != session.endpoint
    if changed or session.connection_state != "connected":
        session.store.disable()
        monitor.close()
        session.setup_endpoint = endpoint
        validate_endpoint(endpoint)
        previous = session.endpoint
        if previous is not None and endpoint.id != previous.id:
            session.device_switches += 1
        elif previous is not None and endpoint != previous:
            session.format_changes += 1
        session.endpoint = endpoint
        session.applied_generation = -1
        session.connection_state = "connected"
        LOGGER.info(
            "Playback device connected: %s, %s Hz, %s channels",
            endpoint.name,
            endpoint.rate,
            endpoint.channels,
        )
    return True
