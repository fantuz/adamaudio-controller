"""Safe listener startup messages, including Winsock errors on exclusive sockets."""

import errno


def listen_error(service: str, port: int, exc: OSError) -> str:
    """Use the requested endpoint only. Never expose platform messages or file paths."""
    code = getattr(exc, "winerror", None) or exc.errno
    name = f"{service} port {port}" if port else f"{service} automatic port"
    if code in (errno.EADDRNOTAVAIL, 10049):
        return f"Not started. Address unavailable for {name}. Choose an address on this computer."
    if code in (errno.EADDRINUSE, 10048):
        reason = "is in use"
    elif code in (errno.EACCES, errno.EPERM, 10013):
        # An exclusive bind on Windows can produce access denied for an occupied port.
        reason = "is in use or blocked"
    else:
        reason = "could not open"
    return f"Not started. {name} {reason}. Choose a free port and retry."
