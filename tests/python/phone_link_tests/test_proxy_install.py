"""``phone-proxy-install``, case for case with the shell suite.

The shell original was ``tests/phone-proxy-install.test.sh`` (64 assertions),
removed in #137. A stub ``adb`` and ``curl`` sit first on PATH and the cache
lives in the sandbox, so the suite needs no phone, no network and no root.
"""

from __future__ import annotations

import unittest
from dataclasses import dataclass
from pathlib import Path

from . import fixtures


@dataclass(frozen=True)
class ShellCase:
    """One section of the shell suite and its Python replacement."""

    section: str
    test: str
    assertions: int


CASES: tuple[ShellCase, ...] = (
    ShellCase("0a", "test_case_00a_fdroid_check_and_cache", 7),
    ShellCase("0b", "test_case_00b_status", 4),
    ShellCase("0c", "test_case_00c_rejections", 4),
    ShellCase("0d", "test_case_00d_pull", 2),
    ShellCase("0e", "test_case_00e_explicit_apk", 2),
    ShellCase("20", "test_case_20_own_app_permission", 2),
    ShellCase("24", "test_case_24_release", 6),
    ShellCase("27", "test_case_27_bad_checksum", 3),
    ShellCase("28", "test_case_28_signature", 6),
    ShellCase("30a", "test_case_30a_listener_returns", 4),
    ShellCase("30b", "test_case_30b_listener_fallback", 3),
    ShellCase("30c", "test_case_30c_auto_start_off", 4),
    ShellCase("30d", "test_case_30d_no_state_file", 5),
    ShellCase("options", "test_case_31_rejected_options", 4),
    ShellCase("32", "test_case_32_bare_release", 4),
    ShellCase("build", "test_case_33_build", 4),
)

SHELL_ASSERTIONS = 64

FDROID_JSON = (
    '{"packageName":"com.tokyoxpa3.androidproxy","suggestedVersionCode":24,'
    '"packages":[{"versionName":"1.7.4","versionCode":24},'
    '{"versionName":"1.7.3","versionCode":23}]}'
)
RELEASE_URL = "http://example.invalid/releases/download/v0.5.0"
RELEASE_JSON = (
    '{"tag_name":"v0.5.0","assets":['
    '{"name":"phone-link-proxy-0.1.0.apk","browser_download_url":"'
    + RELEASE_URL
    + '/phone-link-proxy-0.1.0.apk"},'
    '{"name":"phone-link-proxy-0.1.0.apk.sha256","browser_download_url":"'
    + RELEASE_URL
    + '/phone-link-proxy-0.1.0.apk.sha256"}]}'
)

LISTENER = r"""
case "$*" in
  "cat "*state.txt*) cat "$LOG/listener/state" ;;
  "dumpsys activity service "*)
    if [ -f "$LOG/listener/started" ]; then cat "$LOG/listener/up"
    else cat "$LOG/listener/down"
    fi
    ;;
  "am start-foreground-service "*) touch "$LOG/listener/started" ;;
  "pm path "*) printf 'package:/data/app/x/base.apk\n' ;;
  "dumpsys package "*) printf '    versionName=0.17.0\n' ;;
esac
exit 0
"""


class InstallCase(fixtures.ProxyCase):
    """The release, the cache and the listener an update leaves behind."""

    ASSERTIONS = {case.test: case.assertions for case in CASES}

    @property
    def fdroid_cache(self) -> Path:
        return self.sandbox.cache / "com.tokyoxpa3.androidproxy-1.7.4-24.apk"

    @property
    def release_cache(self) -> Path:
        return self.sandbox.cache / "phone-link-proxy-0.1.0.apk"

    def setUp(self) -> None:
        super().setUp()
        self.sandbox.env.update(
            {
                "PHONE_APK_DIR": str(self.sandbox.cache),
                "PHONE_PROXY_BACKUP": str(self.sandbox.root / "backup.json"),
                "PHONE_PROXY_TRANSFER_WAIT": "0",
                "PHONE_PROXY_WAIT": "0",
            }
        )
        fixtures.proxy_app(self.sandbox, devices=fixtures.TEST_DEVICES, version="1.7.4")
        self.sandbox.write_log("fdroid_json", FDROID_JSON)
        self.sandbox.write_log("release_json", RELEASE_JSON)
        self.sandbox.write_file(self.sandbox.root / "local.apk", "apkbytes")

    def run_fdroid(self, *args: str, env: dict[str, str] | None = None):
        merged = {"PHONE_PROXY_PKG": "com.tokyoxpa3.androidproxy"}
        if env:
            merged.update(env)
        return self.run_proxy("phone-proxy-install", *args, env=merged)

    def run_absent(self, *args: str):
        return self.run_fdroid(*args, env={"ADB_STUB_ABSENT": "1"})

    def run_own(self, *args: str, env: dict[str, str] | None = None):
        merged = {"PHONE_PROXY_PKG": "org.phonelink.proxy"}
        if env:
            merged.update(env)
        return self.run_proxy("phone-proxy-install", *args, env=merged)

    def release_run(self, *args: str, env: dict[str, str] | None = None):
        merged = {
            "PHONE_PROXY_PKG": "org.phonelink.proxy",
            "PHONE_PROXY_REPO": "example/phone-link-proxy",
        }
        if env:
            merged.update(env)
        return self.run_proxy("phone-proxy-install", *args, env=merged)

    def clear_adb(self) -> None:
        self.sandbox.write_log("adb.log", "")

    # -- 0a ------------------------------------------------------------
    def test_case_00a_fdroid_check_and_cache(self) -> None:
        run = self.run_fdroid("--fdroid", "--check")
        self.assert_exit(run, 0, "fresh --fdroid --check exits 0")
        self.assert_true(
            self.fdroid_cache.exists(),
            "cache file keyed by version and versionCode",
        )
        self.assert_false(
            " install " in self.sandbox.read_log("adb.log"),
            "--check never installs",
        )
        before = self.sandbox.read_log("curl.log").count("repo/")
        run = self.run_fdroid("--fdroid", "--check")
        self.assert_exit(run, 0, "cached --fdroid --check exits 0")
        after = self.sandbox.read_log("curl.log").count("repo/")
        self.assert_equal(str(after), str(before), "second run reuses the cache")
        run = self.run_fdroid("--fdroid")
        self.assert_exit(run, 0, "--fdroid installs")
        self.assert_text_contains(
            self.sandbox.read_log("adb.log"),
            f"-s TESTPHONE install -r -g {self.fdroid_cache}",
            "install argv is -s SERIAL install -r -g FILE",
        )

    # -- 0b ------------------------------------------------------------
    def test_case_00b_status(self) -> None:
        run = self.run_fdroid("--fdroid")
        run = self.run_fdroid("--status")
        self.assert_exit(run, 0, "--status exits 0")
        self.assert_contains(run, "version 1.7.4", "--status reports 1.7.4")
        run = self.run_absent("--status")
        self.assert_exit(run, 1, "--status exits 1 when the app is absent")
        self.assert_contains(run, "not installed", "absent --status says so")

    # -- 0c ------------------------------------------------------------
    def test_case_00c_rejections(self) -> None:
        self.assert_exit(
            self.run_fdroid("--fdroid", "--status"), 1, "--fdroid --status is rejected"
        )
        self.assert_exit(
            self.run_fdroid("--fdroid", "/tmp/whatever.apk"),
            1,
            "--fdroid with a path is rejected",
        )
        self.assert_exit(
            self.run_fdroid("--pull", "--fdroid"), 1, "--pull --fdroid is rejected"
        )
        self.assert_exit(self.run_fdroid("--bogus"), 1, "unknown option is rejected")

    # -- 0d ------------------------------------------------------------
    def test_case_00d_pull(self) -> None:
        pull = self.sandbox.root / "pull"
        run = self.run_fdroid("--pull", str(pull))
        self.assert_exit(run, 0, "--pull writes the backup")
        self.assert_true(
            (pull / "com.tokyoxpa3.androidproxy-1.7.4.apk").exists(),
            "pull backup named <pkg>-<version>.apk",
        )

    # -- 0e ------------------------------------------------------------
    def test_case_00e_explicit_apk(self) -> None:
        self.clear_adb()
        run = self.run_fdroid("--check", str(self.sandbox.root / "local.apk"))
        self.assert_exit(run, 0, "--check with an explicit APK exits 0")
        self.assert_false(
            " install " in self.sandbox.read_log("adb.log"),
            "--check with an APK never installs",
        )

    # -- 20 ------------------------------------------------------------
    def test_case_20_own_app_permission(self) -> None:
        self.clear_adb()
        self.run_own(str(self.sandbox.root / "local.apk"))
        self.assert_text_contains(
            self.sandbox.read_log("adb.log"),
            "shell pm grant org.phonelink.proxy "
            "android.permission.WRITE_SECURE_SETTINGS",
            "our APK is granted WRITE_SECURE_SETTINGS",
        )
        self.clear_adb()
        self.run_fdroid(str(self.sandbox.root / "local.apk"))
        self.assert_false(
            "pm grant" in self.sandbox.read_log("adb.log"),
            "the vendored proxy is granted nothing",
        )

    # -- 24 ------------------------------------------------------------
    def test_case_24_release(self) -> None:
        self.release_cache.unlink(missing_ok=True)
        self.clear_adb()
        run = self.release_run("--release", "--check")
        self.assert_exit(run, 0, "--release --check exits 0")
        self.assert_true(
            self.release_cache.exists(),
            "--release caches the asset under its release name",
        )
        self.assert_run(
            run,
            "checksum:" in run.output and "matches the release" in run.output,
            "--release checks the .sha256",
        )
        self.assert_false(
            " install " in self.sandbox.read_log("adb.log"),
            "--release --check never installs",
        )
        self.release_cache.unlink(missing_ok=True)
        self.clear_adb()
        self.release_run("--release")
        self.assert_text_contains(
            self.sandbox.read_log("adb.log"),
            f"-s TESTPHONE install -r -g {self.release_cache}",
            "--release installs the release APK",
        )
        self.clear_adb()
        run = self.release_run("--release", "v0.5.0", "--check")
        self.assert_contains(run, "release: v0.5.0", "--release TAG names the tag")

    # -- 27 ------------------------------------------------------------
    def test_case_27_bad_checksum(self) -> None:
        self.release_cache.unlink(missing_ok=True)
        self.clear_adb()
        run = self.release_run("--release", env={"CURL_STUB_BAD_SUM": "1"})
        self.assert_exit(run, 1, "a bad checksum exits 1")
        self.assert_contains(run, "checksum mismatch", "a bad checksum says so")
        self.assert_false(
            " install " in self.sandbox.read_log("adb.log"),
            "a bad checksum installs nothing",
        )

    # -- 28 ------------------------------------------------------------
    def test_case_28_signature(self) -> None:
        self.clear_adb()
        run = self.run_own(
            str(self.sandbox.root / "local.apk"),
            env={"ADB_STUB_BAD_SIG": "1"},
        )
        self.assert_exit(run, 1, "a signature mismatch exits 1")
        self.assert_run(
            run,
            "signed with a different key" in run.output
            and "--replace-signer" in run.output,
            "a signature mismatch names --replace-signer",
        )
        self.clear_adb()
        run = self.run_own("--replace-signer", str(self.sandbox.root / "local.apk"))
        self.assert_exit(run, 1, "--replace-signer without --yes refuses")
        self.assert_false(
            "uninstall" in self.sandbox.read_log("adb.log"),
            "a refused replacement uninstalls nothing",
        )
        self.clear_adb()
        run = self.release_run(
            "--replace-signer", "--yes", str(self.sandbox.root / "local.apk")
        )
        self.assert_exit(run, 1, "a replace that cannot export exits 1")
        self.assert_false(
            "uninstall org.phonelink.proxy" in self.sandbox.read_log("adb.log"),
            "no export means no uninstall",
        )

    # -- 30a -----------------------------------------------------------
    def listener_phone(self, *, state: str, up: str, down: str) -> Path:
        listener = self.sandbox.log / "listener"
        self.sandbox.write_script(
            listener / "shell", f"#!{fixtures.bash()}\n{LISTENER}"
        )
        self.sandbox.write_log("listener/state", state)
        self.sandbox.write_log("listener/up", up)
        self.sandbox.write_log("listener/down", down)
        (listener / "started").unlink(missing_ok=True)
        return listener / "shell"

    def test_case_30a_listener_returns(self) -> None:
        up = "  state       listening on 0.0.0.0:1081 · 0 clients\n"
        shell = self.listener_phone(
            state="contract_version 1\nauto_start true\nport 1081\n", up=up, down=up
        )
        self.clear_adb()
        run = self.run_own(
            str(self.sandbox.root / "local.apk"),
            env={"ADB_STUB_SHELL": str(shell)},
        )
        self.assert_exit(run, 0, "an update with auto_start on exits 0")
        self.assert_contains(
            run,
            "the proxy is listening on port 1081",
            "auto_start on reports the listener that came back",
        )
        self.assert_false(
            "action.START" in self.sandbox.read_log("adb.log"),
            "a listener that came back is not started again",
        )
        self.assert_absent(
            run, "open the app once", "a returned listener needs no manual start"
        )

    # -- 30b -----------------------------------------------------------
    def test_case_30b_listener_fallback(self) -> None:
        up = "  state       listening on 0.0.0.0:1081 · 0 clients\n"
        shell = self.listener_phone(
            state="contract_version 1\nauto_start true\nport 1081\n", up=up, down=""
        )
        self.clear_adb()
        run = self.run_own(
            str(self.sandbox.root / "local.apk"),
            env={"ADB_STUB_SHELL": str(shell)},
        )
        self.assert_exit(run, 0, "an update that has to start the proxy exits 0")
        self.assert_text_contains(
            self.sandbox.read_log("adb.log"),
            "-a org.phonelink.proxy.action.START",
            "a listener that stays down uses the START fallback",
        )
        self.assert_run(
            run,
            "starting it over adb" in run.output
            and "the proxy is listening on port 1081" in run.output,
            "the fallback reports the listener it started",
        )

    # -- 30c -----------------------------------------------------------
    def test_case_30c_auto_start_off(self) -> None:
        up = "  state       listening on 0.0.0.0:1081 · 0 clients\n"
        shell = self.listener_phone(
            state="contract_version 1\nauto_start false\nport 1081\n", up=up, down=""
        )
        self.clear_adb()
        run = self.run_own(
            str(self.sandbox.root / "local.apk"),
            env={"ADB_STUB_SHELL": str(shell)},
        )
        self.assert_exit(run, 0, "an update with auto_start off exits 0")
        self.assert_run(
            run,
            "auto-start is off" in run.output
            and "stays stopped until it is started" in run.output,
            "auto_start off says the proxy stays stopped",
        )
        self.assert_absent(
            run, "open the app once", "auto_start off needs no manual start line"
        )
        self.assert_false(
            "action.START" in self.sandbox.read_log("adb.log"),
            "auto_start off starts nothing",
        )

    # -- 30d -----------------------------------------------------------
    def test_case_30d_no_state_file(self) -> None:
        up = "  state       listening on 0.0.0.0:1081 · 0 clients\n"
        shell = self.listener_phone(state="", up=up, down="")
        self.clear_adb()
        run = self.run_own(
            str(self.sandbox.root / "local.apk"),
            env={"ADB_STUB_SHELL": str(shell)},
        )
        self.assert_exit(run, 0, "an update without state.txt exits 0")
        self.assert_contains(
            run,
            "the proxy is not running",
            "a missing state.txt reports the stopped listener",
        )
        self.assert_run(
            run,
            not ("Traceback" in run.output or "did not come back" in run.output),
            "a missing state.txt has no traceback or wait",
        )
        self.assert_false(
            "action.START" in self.sandbox.read_log("adb.log"),
            "a missing state.txt starts nothing",
        )
        polls = self.sandbox.read_log("adb.log").count("dumpsys activity service")
        self.assert_true(
            polls <= 2, f"a missing state.txt is observed without polling ({polls})"
        )

    # -- options -------------------------------------------------------
    def test_case_31_rejected_options(self) -> None:
        self.assert_exit(
            self.release_run("--release", "--status"),
            1,
            "--release --status is rejected",
        )
        self.assert_exit(
            self.run_fdroid("--fdroid", "--release"),
            1,
            "--fdroid --release is rejected",
        )
        self.assert_exit(
            self.release_run("--release", "v0.5.0", "v0.4.0"),
            1,
            "--release with two tags is rejected",
        )
        self.assert_exit(
            self.run_own(
                "--replace-signer", "--check", str(self.sandbox.root / "local.apk")
            ),
            1,
            "--replace-signer --check is rejected",
        )

    # -- 32 ------------------------------------------------------------
    def test_case_32_bare_release(self) -> None:
        self.release_cache.unlink(missing_ok=True)
        self.clear_adb()
        run = self.release_run("--check")
        self.assert_exit(run, 0, "a bare --check exits 0")
        self.assert_contains(
            run, "release: latest", "a bare --check reads the newest release"
        )
        self.assert_false(
            " install " in self.sandbox.read_log("adb.log"),
            "a bare --check never installs",
        )
        self.release_cache.unlink(missing_ok=True)
        self.clear_adb()
        self.release_run()
        self.assert_text_contains(
            self.sandbox.read_log("adb.log"),
            f"-s TESTPHONE install -r -g {self.release_cache}",
            "a bare install fetches the newest release",
        )

    # -- build ---------------------------------------------------------
    def test_case_33_build(self) -> None:
        run = self.run_fdroid("--build")
        self.assert_exit(run, 1, "--build exits 1")
        self.assert_contains(
            run, "built in its own repository", "--build names the app's repository"
        )
        self.assert_contains(
            run, "MBanucu/phone-link-proxy", "--build names where the app lives"
        )
        run = self.run_fdroid("--build", "--check")
        self.assert_exit(run, 1, "--build --check exits 1")

    # -- parity --------------------------------------------------------
    def test_case_inventory(self) -> None:
        """Every ported section has one Python test and its assertions."""
        names = {
            name
            for name in dir(type(self))
            if name.startswith("test_case_") and name != "test_case_inventory"
        }
        self.assertEqual({case.test for case in CASES}, names)
        self.assertEqual(len(CASES), 16)
        self.assertEqual(len({case.section for case in CASES}), 16)
        self.assertEqual(sum(case.assertions for case in CASES), SHELL_ASSERTIONS)


if __name__ == "__main__":
    unittest.main()
