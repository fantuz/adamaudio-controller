"""Explicit loopback stress run, outside unittest discovery. No audio or device access."""

from time import monotonic

from adamcontroller.servicetest import Service, cycle


def stress_https(rounds=250):
    started = monotonic()
    keys, pins = set(), set()
    for index in range(rounds):
        for service in Service:
            cert = cycle(service)
            if cert.public_key in keys or cert.fingerprint in pins:
                raise AssertionError(f"Repeated identity on {service.name} in round {index + 1}")
            keys.add(cert.public_key)
            pins.add(cert.fingerprint)
    print(
        f"PASS {len(keys)} HTTPS starts, denials, authenticated reads and stops "
        f"({rounds} per service), {len(pins)} unique certificates and keys "
        f"in {monotonic() - started:.2f}s"
    )


if __name__ == "__main__":
    stress_https()
