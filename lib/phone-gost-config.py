#!/usr/bin/env python3
"""Render the relay's gost config with the runtime host and the password.

The store template keeps the two listeners and the SOCKS chain; only the
address of the phone's proxy and its password change at run time.  The relay
picks the reachable host and the port from /run/phone-link first, so this
script receives them as arguments, and the password comes from the unit's
root-only EnvironmentFile.  The result is written 0600 and gost is started
with ``-C`` alone, so the credential never reaches argv and another user
cannot read it from ``/proc/<pid>/cmdline``.

    phone-gost-config.py TEMPLATE TARGET HOST PORT

PHONE_SOCKS_PASS must be in the environment (the unit's EnvironmentFile).
"""

import json
import os
import sys
import tempfile


def main(argv):
    if len(argv) != 5:
        sys.stderr.write(__doc__)
        return 2
    template, target, host, port = argv[1:5]

    try:
        port_number = int(port)
    except ValueError:
        sys.stderr.write(f"invalid port: {port!r}\n")
        return 2
    if not 0 < port_number < 65536:
        sys.stderr.write(f"invalid port: {port!r}\n")
        return 2

    try:
        password = os.environ["PHONE_SOCKS_PASS"]
    except KeyError:
        sys.stderr.write("PHONE_SOCKS_PASS is not set\n")
        return 1

    with open(template, encoding="utf-8") as f:
        config = json.load(f)
    node = config["chains"][0]["hops"][0]["nodes"][0]
    node["addr"] = f"{host}:{port_number}"
    node["connector"]["auth"]["password"] = password

    directory = os.path.dirname(target)
    os.makedirs(directory, mode=0o700, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".gost.", dir=directory)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(config, f, indent=2)
            f.write("\n")
        os.replace(tmp, target)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
