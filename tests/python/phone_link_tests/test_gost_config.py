"""The relay's gost config renderer: the password reaches gost only by file.

The relay passes the host and the port the runtime files chose, so the tests
fix both and check that the rendered JSON carries them, that any character in
the password survives, and that the file is root-only.  The missing-password
case fails instead of starting gost with an empty credential.
"""

from __future__ import annotations

import json
import stat
import sys
import unittest

from .harness import ROOT, Case

SCRIPT = ROOT / "lib" / "phone-gost-config.py"

TEMPLATE = """\
{
  "services": [
    {
      "name": "socks",
      "addr": "127.0.0.1:1081",
      "handler": { "type": "socks5", "chain": "phone" },
      "listener": { "type": "tcp" }
    }
  ],
  "chains": [
    {
      "name": "phone",
      "hops": [
        {
          "name": "hop-0",
          "nodes": [
            {
              "name": "node-0",
              "addr": "@PHONE_SOCKS_HOST@:@PHONE_SOCKS_PORT@",
              "connector": {
                "type": "socks5",
                "auth": {
                  "username": "proxy",
                  "password": "@PHONE_SOCKS_PASS@"
                }
              },
              "dialer": { "type": "tcp" }
            }
          ]
        }
      ]
    }
  ]
}
"""


class GostConfigCase(Case):
    def setUp(self) -> None:
        super().setUp()
        self.template = self.sandbox.root / "template.json"
        self.template.write_text(TEMPLATE, encoding="utf-8")
        self.target = self.sandbox.root / "run" / "phone-link" / "gost.json"

    def render(
        self,
        *,
        password: str | None = "secret",
        host: str = "10.9.9.9",
        port: str = "1080",
    ) -> tuple[int, str]:
        env = {"PYTHONDONTWRITEBYTECODE": "1"}
        if password is not None:
            env["PHONE_SOCKS_PASS"] = password
        run = self.sandbox.execute(
            [
                sys.executable or "python3",
                str(SCRIPT),
                str(self.template),
                str(self.target),
                host,
                port,
            ],
            env=env,
        )
        return run.code, run.output

    def config(self) -> dict:
        return json.loads(self.target.read_text(encoding="utf-8"))

    def test_renders_host_port_and_password(self) -> None:
        code, output = self.render(password="s3cr'et\"$x", host="10.23.190.38")
        self.assert_equal(code, 0, f"the renderer succeeds\n{output}")
        node = self.config()["chains"][0]["hops"][0]["nodes"][0]
        self.assert_equal(node["addr"], "10.23.190.38:1080", "the runtime host wins")
        self.assert_equal(
            node["connector"]["auth"]["password"],
            "s3cr'et\"$x",
            "every character in the password survives JSON",
        )
        self.assert_equal(
            node["connector"]["auth"]["username"],
            "proxy",
            "the non-secret user stays in the template",
        )

    def test_target_is_root_only(self) -> None:
        code, output = self.render()
        self.assert_equal(code, 0, f"the renderer succeeds\n{output}")
        mode = stat.S_IMODE(self.target.stat().st_mode)
        self.assert_equal(mode, 0o600, "the rendered config stays root-only")
        self.assert_false(
            self.target.read_text(encoding="utf-8").find("@PHONE_SOCKS") >= 0,
            "no placeholder survives in the rendered config",
        )

    def test_missing_password_fails_closed(self) -> None:
        code, output = self.render(password=None)
        self.assert_equal(code, 1, "a missing password fails")
        self.assert_text_contains(
            output, "PHONE_SOCKS_PASS is not set", "the failure names the key"
        )
        self.assert_false(
            self.target.exists(), "no config is written without a password"
        )


if __name__ == "__main__":
    unittest.main()
