"""The doctor's context suite, ported from phone-doctor-context.test.sh.

The cases drive ``phone_doctor.context`` and ``phone_link.settings`` directly:
the secrets parser, the proxy-port fallback, the module's configuration file,
the nft path and the one-time initialisation of the lazy caches under threads.
No phone, network or root is involved, so they run as ordinary Python.
"""

from __future__ import annotations

import textwrap
import unittest

from .harness import PYTHONPATH, Case, Run
from .test_doctor import ShellCase

CASES: tuple[ShellCase, ...] = (
    ShellCase("1", "test_context_01_secrets_parser", 1),
    ShellCase("2", "test_context_02_command_parser", 1),
    ShellCase("3", "test_context_03_environment_port", 1),
    ShellCase("4", "test_context_04_port_fallback", 3),
    ShellCase("5", "test_context_05_module_configuration", 2),
    ShellCase("6", "test_context_06_environment_wins", 1),
    ShellCase("7", "test_context_07_declarative_profile", 2),
    ShellCase("8", "test_context_08_nft_resolution", 1),
    ShellCase("9", "test_context_09_concurrent_caches", 1),
)

SHELL_ASSERTIONS = 13

SECRETS = """\
# a comment
PHONE_SOCKS_PASS=plain
export PHONE_PIN="1234"
export PHONE_AP_PASS='ap pass'
export PHONE_EMPTY=""
BARE=
"""

CONFIG = """\
PHONE_AP_IF='wlptest9'
PHONE_AP_CON='TestLink'
PHONE_AP_SSID='A link with spaces'
PHONE_AP_ADDRESS='10.42.0.1/24'
PHONE_AP_BAND='bg'
PHONE_AP_CHANNEL='6'
PHONE_AP_CHANNEL_WIDTH='40'
PHONE_PROXY_HOST='10.9.9.9'
PHONE_PROXY_HOSTS='10.9.9.8 10.23.190.38'
PHONE_PROXY_PORT='1081'
PHONE_PROXY_USER='linkuser'
PHONE_SECRETS='/etc/nixos/test-secrets'
PHONE_RUNTIME_PORT_FILE='/run/test-link/proxy-port'
"""


class DoctorContextCase(Case):
    ASSERTIONS = {case.test: case.assertions for case in CASES}

    def setUp(self) -> None:
        super().setUp()
        self.secrets_path = self.sandbox.log / "secrets"
        self.secrets_path.write_text(SECRETS, encoding="utf-8")
        self.secrets_path.chmod(0o600)

    def py(self, code: str, *args: str, env: dict[str, str] | None = None) -> Run:
        merged = {"PYTHONPATH": PYTHONPATH}
        if env:
            merged.update(env)
        return self.sandbox.run_python(textwrap.dedent(code), *args, env=merged)

    # -- 1 -------------------------------------------------------------
    def test_context_01_secrets_parser(self) -> None:
        run = self.py(
            """\
            import sys

            from phone_doctor.context import Context

            values = Context({"PHONE_SECRETS": sys.argv[1]}).secrets()
            print(values["PHONE_SOCKS_PASS"])
            print(values["PHONE_PIN"])
            print(values["PHONE_AP_PASS"])
            print(repr(values["PHONE_EMPTY"]))
            """,
            str(self.secrets_path),
        )
        self.assert_run(
            run,
            run.stdout == "plain\n1234\nap pass\n''\n",
            "parses exported and quoted secrets",
        )

    # -- 2 -------------------------------------------------------------
    def test_context_02_command_parser(self) -> None:
        run = self.py(
            """\
            import sys

            from phone_link import phone
            from phone_doctor.context import Context

            doctor = Context({"PHONE_SECRETS": sys.argv[1]}).secrets()
            command = phone.read_secrets()
            assert doctor == command, (doctor, command)
            print("same")
            """,
            str(self.secrets_path),
            env={"PHONE_SECRETS": str(self.secrets_path)},
        )
        self.assert_run(run, run.stdout == "same\n", "agrees with the command parser")

    # -- 3 -------------------------------------------------------------
    def test_context_03_environment_port(self) -> None:
        run = self.py(
            """\
            from phone_doctor.context import Context

            print(Context({"PHONE_PROXY_PORT": "1081"}).proxy_port)
            """
        )
        self.assert_run(run, run.stdout == "1081\n", "accepts a valid environment port")

    # -- 4 -------------------------------------------------------------
    def test_context_04_port_fallback(self) -> None:
        port_file = self.sandbox.root / "runtime-port"
        port_file.write_text("1082\n", encoding="utf-8")
        run = self.py(
            """\
            import sys

            from phone_doctor.context import Context

            print(
                Context(
                    {
                        "PHONE_PROXY_PORT": "typo",
                        "PHONE_RUNTIME_PORT_FILE": sys.argv[1],
                    }
                ).proxy_port
            )
            """,
            str(port_file),
        )
        self.assert_run(
            run,
            run.stdout == "1082\n",
            "ignores a typo and reads the runtime file",
        )

        port_file.unlink()
        run = self.py(
            """\
            import sys

            from phone_doctor.context import Context

            print(
                Context(
                    {
                        "PHONE_PROXY_PORT": "70000",
                        "PHONE_RUNTIME_PORT_FILE": sys.argv[1],
                        "PHONE_CONFIG_FILE": "/nonexistent",
                    }
                ).proxy_port
            )
            """,
            str(port_file),
        )
        self.assert_run(run, run.stdout == "1080\n", "rejects an out-of-range port")

        port_file.write_text("nope\n", encoding="utf-8")
        run = self.py(
            """\
            import sys

            from phone_doctor.context import Context

            print(
                Context(
                    {
                        "PHONE_PROXY_PORT": "0",
                        "PHONE_RUNTIME_PORT_FILE": sys.argv[1],
                        "PHONE_CONFIG_FILE": "/nonexistent",
                    }
                ).proxy_port
            )
            """,
            str(port_file),
        )
        self.assert_run(
            run,
            run.stdout == "1080\n",
            "rejects zero and a bad runtime file",
        )

    # -- 5 -------------------------------------------------------------
    def test_context_05_module_configuration(self) -> None:
        config = self.sandbox.log / "env"
        config.write_text(CONFIG, encoding="utf-8")

        run = self.py(
            """\
            from phone_link import settings

            print(settings.PHONE_AP_IF)
            print(settings.PHONE_AP_CON)
            print(settings.PHONE_AP_SSID)
            print(settings.PHONE_AP_ADDRESS)
            print(settings.PHONE_AP_BAND)
            print(settings.PHONE_AP_CHANNEL)
            print(settings.PHONE_AP_CHANNEL_WIDTH)
            print(settings.PHONE_PROXY_HOST)
            print(" ".join(settings.PHONE_PROXY_HOSTS))
            print(settings.PHONE_PROXY_PORT)
            print(settings.PHONE_PROXY_USER)
            print(settings.PHONE_SECRETS)
            print(settings.PHONE_RUNTIME_PORT_FILE)
            """,
            env={
                "PHONE_CONFIG_FILE": str(config),
                "PHONE_SECRETS": "",
                "PHONE_RUNTIME_PORT_FILE": "",
            },
        )
        self.assert_run(
            run,
            run.stdout
            == (
                "wlptest9\n"
                "TestLink\n"
                "A link with spaces\n"
                "10.42.0.1/24\n"
                "bg\n"
                "6\n"
                "40\n"
                "10.9.9.9\n"
                "10.9.9.8 10.23.190.38\n"
                "1081\n"
                "linkuser\n"
                "/etc/nixos/test-secrets\n"
                "/run/test-link/proxy-port\n"
            ),
            "the module configuration reaches settings",
        )

        run = self.py(
            """\
            import sys

            from phone_doctor.context import Context

            ctx = Context({"PHONE_CONFIG_FILE": sys.argv[1]})
            print(ctx.ap_if)
            print(ctx.ap_con)
            print(ctx.proxy_host)
            print(ctx.proxy_port)
            print(ctx.proxy_user)
            print(ctx.secrets_file)
            """,
            str(config),
        )
        self.assert_run(
            run,
            run.stdout
            == (
                "wlptest9\n"
                "TestLink\n"
                "10.9.9.9\n"
                "1081\n"
                "linkuser\n"
                "/etc/nixos/test-secrets\n"
            ),
            "the module configuration reaches the doctor",
        )

    # -- 6 -------------------------------------------------------------
    def test_context_06_environment_wins(self) -> None:
        config = self.sandbox.log / "env"
        config.write_text(CONFIG, encoding="utf-8")
        run = self.py(
            """\
            from phone_link import settings

            print(settings.PHONE_AP_IF)
            """,
            env={"PHONE_CONFIG_FILE": str(config), "PHONE_AP_IF": "envif"},
        )
        self.assert_run(
            run,
            run.stdout == "envif\n",
            "the environment wins over the module file",
        )

    # -- 7 -------------------------------------------------------------
    def test_context_07_declarative_profile(self) -> None:
        config = self.sandbox.log / "env"
        config.write_text(CONFIG, encoding="utf-8")
        profile = self.sandbox.log / "ap-profile"
        env = {"PHONE_CONFIG_FILE": str(config), "PHONE_AP_DECLARATIVE": str(profile)}

        profile.write_text("TestLink\n", encoding="utf-8")
        run = self.py(
            """\
            from phone_link import phone

            print(phone.ap_declarative())
            """,
            env=env,
        )
        self.assert_run(
            run,
            run.stdout == "True\n",
            "a non-default AP name is declarative",
        )

        profile.write_text("phonelink\n", encoding="utf-8")
        run = self.py(
            """\
            from phone_link import phone

            print(phone.ap_declarative())
            """,
            env=env,
        )
        self.assert_run(
            run,
            run.stdout == "False\n",
            "the built-in name is not treated as the configured one",
        )

    # -- 8 -------------------------------------------------------------
    def test_context_08_nft_resolution(self) -> None:
        env_dir = self.sandbox.log / "nft-env"
        path_dir = self.sandbox.log / "nft-path"
        env_nft = env_dir / "nft"
        file_nft = env_dir / "module-nft"
        path_nft = path_dir / "nft"
        for path in (env_nft, file_nft, path_nft):
            self.sandbox.write_script(path, "#!/bin/sh\nexit 0\n")
        missing_nft = self.sandbox.log / "no-such-nft"
        config = self.sandbox.log / "nft-config"
        config.write_text(f"PHONE_NFT='{file_nft}'\n", encoding="utf-8")
        bad_config = self.sandbox.log / "nft-bad-config"
        bad_config.write_text(f"PHONE_NFT='{missing_nft}'\n", encoding="utf-8")
        missing_config = self.sandbox.log / "no-such-env"

        run = self.py(
            """\
            import sys

            from phone_doctor.context import Context

            config, env_nft, missing_config, path_dir, bad_config = sys.argv[1:6]
            print(Context({"PHONE_CONFIG_FILE": config, "PHONE_NFT": env_nft}).nft)
            print(Context({"PHONE_CONFIG_FILE": config}).nft)
            print(Context({"PHONE_CONFIG_FILE": missing_config, "PATH": path_dir}).nft)
            print(Context({"PHONE_CONFIG_FILE": bad_config, "PATH": path_dir}).nft)
            print(
                Context(
                    {"PHONE_CONFIG_FILE": missing_config, "PATH": "/nonexistent"}
                ).nft
            )
            print(Context({"PHONE_CONFIG_FILE": missing_config}).have(env_nft))
            print(
                Context(
                    {"PHONE_CONFIG_FILE": missing_config, "PATH": "/nonexistent"}
                ).have("nft")
            )
            """,
            str(config),
            str(env_nft),
            str(missing_config),
            str(path_dir),
            str(bad_config),
        )
        self.assert_run(
            run,
            run.stdout
            == (f"{env_nft}\n{file_nft}\n{path_nft}\n{path_nft}\nNone\nTrue\nFalse\n"),
            "resolves nft through the environment, the module file and PATH",
        )

    # -- 9 -------------------------------------------------------------
    def test_context_09_concurrent_caches(self) -> None:
        run = self.py(
            """\
            import threading
            import time
            from concurrent.futures import ThreadPoolExecutor

            import phone_doctor.context as context
            from phone_doctor.context import Context

            serial_calls = 0
            serial_lock = threading.Lock()

            def resolve(_env):
                global serial_calls
                with serial_lock:
                    serial_calls += 1
                time.sleep(0.05)
                return "SERIAL"

            context.resolve_serial = resolve

            class CountingSecrets:
                def __init__(self):
                    self.calls = 0
                    self.lock = threading.Lock()

                def read_text(self):
                    with self.lock:
                        self.calls += 1
                    time.sleep(0.05)
                    return "PHONE_SOCKS_PASS=secret\\nPHONE_PIN=1234\\n"

            class CountingContext(Context):
                def __init__(self):
                    super().__init__({"PHONE_CONFIG_FILE": "/nonexistent"})
                    self.secret_path = CountingSecrets()
                    self.profile_calls = 0
                    self.profile_lock = threading.Lock()

                @property
                def secrets_file(self):
                    return self.secret_path

                def text(self, argv, timeout=None):
                    if argv and argv[0] == "nmcli":
                        with self.profile_lock:
                            self.profile_calls += 1
                        time.sleep(0.05)
                        return "phonelink\\n"
                    return ""

            ctx = CountingContext()

            def work(_index):
                return (
                    ctx.serial,
                    ctx.secrets()["PHONE_PIN"],
                    ctx.profile_exists(),
                    ctx.serial_error,
                )

            with ThreadPoolExecutor(max_workers=8) as pool:
                answers = list(pool.map(work, range(8)))

            assert answers == [("SERIAL", "1234", True, "")] * 8, answers
            assert serial_calls == 1, serial_calls
            assert ctx.secret_path.calls == 1, ctx.secret_path.calls
            assert ctx.profile_calls == 1, ctx.profile_calls
            print("initialised-once")
            """
        )
        self.assert_run(
            run,
            run.stdout == "initialised-once\n",
            "concurrent caches initialise once",
        )

    # -- parity --------------------------------------------------------
    def test_case_inventory(self) -> None:
        names = {name for name in dir(type(self)) if name.startswith("test_context_")}
        self.assertEqual(
            {case.test for case in CASES},
            names,
            "CASES and the test methods disagree",
        )
        self.assertEqual(len(CASES), 9)
        self.assertEqual(len({case.section for case in CASES}), 9)
        self.assertEqual(sum(case.assertions for case in CASES), SHELL_ASSERTIONS)


if __name__ == "__main__":
    unittest.main()
