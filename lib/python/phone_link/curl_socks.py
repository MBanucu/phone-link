"""curl's SOCKS options, with the credential kept out of argv.

curl takes a SOCKS credential in the proxy address (``user:pass@host:port``) or
in ``--proxy-user``, and both put it on the command line, where ``ps`` and
``/proc/<pid>/cmdline`` show it to every user.  A config file read from stdin
(``--config -``) has the same ``proxy-user`` option without the argv: this
module is the one place that builds both halves, so every caller quotes the
value the same way and no caller has to know the syntax.

The command line keeps the plain ``--socks5-hostname host:port``.  The caller
passes the credential as configured — not URL-encoded.  The older code encoded
it for the address, and curl decoded the address back before using it, so the
raw form is the same credential curl sees today; ``proxy-user`` does not decode
anything, which is exactly why it must be given raw.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Socks:
    """The options for one curl call through a SOCKS proxy.

    ``argv`` is safe to log and may be printed or recorded; ``stdin`` is the
    ``--config -`` body that carries the credential, or ``None`` when the
    listener takes no authentication.  A caller passes both to its command
    runner: the options on the command line, the body on stdin.
    """

    argv: tuple[str, ...]
    stdin: str | None


def _quote(value: str) -> str:
    """Escape VALUE for curl's double-quoted config string.

    curl understands ``\\\\`` and ``\\"`` inside the quotes; leaving either
    unescaped would end the value early or change it, so both are doubled.
    """
    return value.replace("\\", "\\\\").replace('"', '\\"')


def socks(host: str, port: str | int, user: str = "", password: str = "") -> Socks:
    """The options that route curl through HOST:PORT with USER and PASSWORD.

    An empty user and password mean a listener without authentication, which
    an anonymous saved proxy is: the credential is left off rather than sent
    as an empty one.  A user alone or a password alone still authenticates,
    as the address form did.
    """
    address = f"{host}:{port}"
    if not user and not password:
        return Socks(("--socks5-hostname", address), None)
    credential = f"{_quote(user)}:{_quote(password)}"
    return Socks(
        ("--socks5-hostname", address, "--config", "-"),
        f'proxy-user = "{credential}"\n',
    )
