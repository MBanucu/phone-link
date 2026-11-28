"""gui-status-stream, case for case with tests/gui-status-stream.test.sh.

The shell suite this replaced imported the status model without GTK and proved
the NDJSON parser, the pending -> result state machine, the refusal of unknown
or out-of-order ids, the first-run skeleton and the error path that restores
the last report.  It is still hermetic: no display and no GTK are imported.
"""

from __future__ import annotations

import importlib
import json
import sys
import unittest
from dataclasses import dataclass

from .harness import ROOT, Case

sys.path.insert(0, str(ROOT / "lib" / "python"))
status_model = importlib.import_module("phone_link_gui.status_model")

PENDING = status_model.PENDING
StatusStream = status_model.StatusStream
parse_line = status_model.parse_line


@dataclass(frozen=True)
class ShellCase:
    """The shell suite's one ok, with the Python checks it wrapped."""

    section: str
    test: str
    assertions: int


CASES: tuple[ShellCase, ...] = (
    ShellCase("1", "test_case_01_parser_and_row_state_machine", 43),
)

SHELL_ASSERTIONS = 43


def report() -> dict:
    return {
        "ready": True,
        "counts": {"ok": 2, "warn": 0, "fail": 0, "skip": 0},
        "sections": [
            {
                "name": "[a]",
                "results": [
                    {"status": "ok", "id": "a1", "label": "a one", "detail": "old"},
                    {"status": "ok", "id": "a2", "label": "a two", "detail": "old"},
                ],
            },
            {
                "name": "[b]",
                "results": [
                    {"status": "ok", "id": "b1", "label": "b one", "detail": "old"},
                ],
            },
        ],
    }


def result_event(section: str, cid: str, status: str, detail: str = "new") -> dict:
    return {
        "event": "result",
        "section": section,
        "result": {"status": status, "id": cid, "label": cid, "detail": detail},
    }


class GuiStatusStreamCase(Case):
    """The status model, with no sandbox command and no display."""

    ASSERTIONS = {case.test: case.assertions for case in CASES}

    # -- 1 -------------------------------------------------------------
    def test_case_01_parser_and_row_state_machine(self) -> None:
        # -- parser -----------------------------------------------------
        self.assert_equal(parse_line(""), None, "an empty line is not an event")
        self.assert_equal(parse_line("   "), None, "a blank line is not an event")
        self.assert_equal(
            parse_line("warning: adb is slow"),
            None,
            "a warning is not an event",
        )
        self.assert_equal(parse_line("{not json"), None, "broken JSON is not an event")
        self.assert_equal(parse_line('["event"]'), None, "a list is not an event")
        self.assert_equal(
            parse_line('{"event": "unknown"}'), None, "an unknown event is ignored"
        )
        self.assert_equal(
            parse_line('{"event": "section", "name": "[flake]"}'),
            {"event": "section", "name": "[flake]"},
            "a section event is parsed",
        )
        result = {"event": "result", "section": "[flake]", "result": {"id": "x"}}
        self.assert_equal(
            parse_line(json.dumps(result)), result, "a result event is parsed"
        )
        self.assert_equal(
            parse_line('{"event": "done", "ready": true, "counts": {}}')["event"],
            "done",
            "a done event is parsed",
        )

        # -- pending -> result -----------------------------------------
        stream = StatusStream(report=report())
        self.assert_equal(stream.ready, True, "the last report's ready is kept")
        self.assert_equal(stream.total_rows(), 3, "the report seeds three rows")
        stream.begin()
        self.assert_equal(
            all(row.pending for rows in stream.rows.values() for row in rows.values()),
            True,
            "begin marks every row pending",
        )
        self.assert_equal(stream.reported_rows(), 0, "no row has reported yet")
        self.assert_equal(
            stream.counts(),
            {"ok": 0, "warn": 0, "fail": 0, "skip": 0},
            "pending rows are not counted",
        )

        change = stream.apply(result_event("[a]", "a1", "fail"))
        self.assert_equal(
            (change.accepted, change.new_row, change.row.status),
            (True, False, "fail"),
            "a result updates the seeded row in place",
        )
        self.assert_equal(
            (stream.counts()["fail"], stream.reported_rows()),
            (1, 1),
            "the result is counted and reported",
        )
        self.assert_equal(
            stream.apply(result_event("[a]", "a1", "ok")).row.status,
            "ok",
            "a repeated event updates the row rather than adding one",
        )
        self.assert_equal(
            len(stream.rows["[a]"]), 2, "the repeated event did not add a row"
        )
        self.assert_equal(
            stream.apply(
                {
                    "event": "done",
                    "ready": False,
                    "counts": {"ok": 3, "warn": 0, "fail": 0, "skip": 0},
                }
            ).accepted,
            True,
            "the done event is accepted",
        )
        self.assert_equal(
            (stream.done, stream.ready), (True, False), "done records the verdict"
        )
        self.assert_equal(
            stream.rows["[a]"]["a1"].status,
            "ok",
            "the check that never sent a result keeps the last report's value",
        )
        self.assert_equal(
            stream.rows["[a]"]["a2"].status, "ok", "the unfinished row is restored"
        )
        self.assert_equal(
            stream.rows["[b]"]["b1"].status, "ok", "the other section is restored"
        )
        self.assert_equal(stream.reported_rows(), 3, "every row reports after done")
        self.assert_equal(
            stream.payload()["sections"][0]["results"][0]["id"],
            "a1",
            "the payload keeps the report's row order",
        )

        # -- unknown and out-of-order ids are ignored ------------------
        stream = StatusStream(report=report())
        stream.begin()
        self.assert_equal(
            stream.apply(result_event("[a]", "nope", "fail")).accepted,
            False,
            "an unknown id is refused",
        )
        self.assert_equal(
            stream.apply(result_event("[missing]", "a1", "fail")).accepted,
            False,
            "an unknown section is refused",
        )
        self.assert_equal(
            stream.apply(result_event("[b]", "a1", "fail")).accepted,
            False,
            "an id from another section is refused",
        )
        self.assert_equal(stream.total_rows(), 3, "refused events add no rows")
        self.assert_equal(
            all(row.pending for rows in stream.rows.values() for row in rows.values()),
            True,
            "refused events leave every row pending",
        )

        # -- first run: no report, section skeleton, results define rows
        stream = StatusStream(["[a]", "[b]"])
        self.assert_equal(stream.total_rows(), 0, "the skeleton starts with no rows")
        stream.begin()
        self.assert_equal(
            stream.apply({"event": "section", "name": "[a]"}).new_section,
            False,
            "the skeleton already has the section",
        )
        change = stream.apply(result_event("[a]", "new1", "warn"))
        self.assert_equal(
            (change.accepted, change.new_row),
            (True, True),
            "a first-run result adds its row",
        )
        self.assert_equal(
            stream.apply(result_event("[a]", "new2", "ok")).new_row,
            True,
            "a second first-run result adds its row",
        )
        stream.apply({"event": "done", "ready": True, "counts": {}})
        self.assert_equal(stream.ready, True, "the first run records its verdict")
        self.assert_equal(
            [row.cid for row in stream.rows["[a]"].values()],
            ["new1", "new2"],
            "the rows keep the event order",
        )
        self.assert_equal(stream.rows["[b]"], {}, "the empty section stays empty")

        # -- error path: restore the last report, keep the error --------
        stream = StatusStream(report=report())
        stream.begin()
        stream.apply(result_event("[a]", "a1", "fail"))
        stream.fail("phone-doctor exited 1")
        self.assert_equal(stream.error, "phone-doctor exited 1", "the error is kept")
        self.assert_equal(stream.done, False, "a failed run is not done")
        self.assert_equal(
            stream.rows["[a]"]["a1"].status, "ok", "the failed row is restored"
        )
        self.assert_equal(
            stream.rows["[a]"]["a1"].detail, "old", "the restored detail is the old one"
        )
        self.assert_equal(
            stream.rows["[a]"]["a2"].status, "ok", "the untouched row is unchanged"
        )
        self.assert_equal(
            stream.counts(),
            {"ok": 3, "warn": 0, "fail": 0, "skip": 0},
            "the restored report's counts are back",
        )

    # -- parity --------------------------------------------------------
    def test_case_inventory(self) -> None:
        """Every ported section has one Python test and its assertions."""
        names = {
            name
            for name in dir(type(self))
            if name.startswith("test_case_") and name != "test_case_inventory"
        }
        self.assertEqual(
            {case.test for case in CASES},
            names,
            "CASES and the test methods disagree",
        )
        self.assertEqual(len(CASES), 1)
        self.assertEqual(len({case.section for case in CASES}), 1)
        self.assertEqual(sum(case.assertions for case in CASES), SHELL_ASSERTIONS)


if __name__ == "__main__":
    unittest.main()
