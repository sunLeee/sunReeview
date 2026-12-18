"""Make HTTPS use the operating system's certificate store.

A school or company network can inspect TLS with its own root certificate. That root is in the
OS store but not in the CA bundle that Python ships, so GitHub calls fail with
``CERTIFICATE_VERIFY_FAILED`` and the app reports "No connection". ``truststore`` hands the
check to the OS (Keychain on macOS, the certificate store on Windows).
"""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)


def use_system_trust() -> bool:
    """Switch ``ssl`` to the OS certificate store. Returns False when that is not possible.

    The call is safe to repeat. A failure keeps Python's own bundle, so the app still starts.
    """
    try:
        import truststore

        truststore.inject_into_ssl()
    except Exception:  # noqa: BLE001 - any failure here must not stop the app
        logger.warning("could not use the OS certificate store; Python's bundle stays")
        return False
    return True
