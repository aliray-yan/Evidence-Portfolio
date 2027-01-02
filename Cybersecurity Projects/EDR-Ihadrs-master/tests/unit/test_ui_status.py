"""The desktop app must not claim protection the daemon does not report."""
from __future__ import annotations

import os
import sys

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication

from ihadrs.ui.main_window import IHADRSStatusBar
from ihadrs.ui.tabs.monitor_tab import MonitorTab

PARTIAL = {"state": "partial", "summary": "Partly protected: 1 of 2 monitors working"}


@pytest.fixture(scope="module", autouse=True)
def qapp():
    yield QApplication.instance() or QApplication(sys.argv)


def test_status_bar_shows_the_reported_protection():
    bar = IHADRSStatusBar()
    bar.update_status(True, 0, {"state": "protected", "summary": "Protected"})
    assert "PROTECTED" in bar._prot.text() and bar._prot.objectName() == "status_healthy"
    bar.update_status(True, 0, PARTIAL)
    assert "1 OF 2" in bar._prot.text() and bar._prot.objectName() == "status_degraded"
    bar.update_status(True, 0, {"state": "unprotected", "summary": "Not protected: no monitors working"})
    assert "NOT PROTECTED" in bar._prot.text() and bar._prot.objectName() == "status_critical"
    bar.update_status(True, 0)  # the daemon said nothing about protection
    assert "PROTECTED" not in bar._prot.text()


def test_monitor_tab_shows_protection_and_disabled_rules():
    tab = MonitorTab()
    assert tab._threats_lbl.text() == "--"
    tab.update_status({
        "monitors": [{"name": "a", "running": True}, {"name": "b", "running": False}],
        "detection": {"rule_count": 28, "rule_total": 30}, "protection": PARTIAL,
    })
    assert "PARTLY PROTECTED" in tab._prot_lbl.text()
    assert tab._rules_lbl.text() == "28 of 30"
    assert tab._mons_lbl.text() == "1"


def test_monitor_tab_forgets_protection_when_disconnected():
    tab = MonitorTab()
    tab.update_status({"monitors": [], "detection": {}, "protection": {"state": "protected", "summary": "Protected"}})
    tab.show_error("HTTP 500 from the daemon")
    assert "PROTECTED" not in tab._prot_lbl.text()
    assert "HTTP 500" in tab._prot_lbl.text()
