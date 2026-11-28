"""The laptop's live harness, in Python.

Two drivers used to be bash state machines: ``hairpin-measure.sh`` and
``doctor-fix-proxy.sh``.  They still keep their names and their command lines,
but only as launchers; the measurement, the parsers, the evidence rows and the
repair loop live here.  The pure parts are covered by ``tests/python``.

Nothing in this package is installed or imported by a command: it is run from a
checkout, over adb/curl/systemctl/nft, by a person in a maintenance window.
"""
