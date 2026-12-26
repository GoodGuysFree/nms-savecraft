"""The driver's own guard: a scenario that leaves the window working, with no dialog open, fails
(the side bar ignores clicks then: "A change is being written", a tester's report on 0.1.5)."""
from __future__ import annotations

import pytest

from .driver import ScenarioError


def test_a_window_left_working_fails_the_scenario(driver):
    def scenario(d):
        yield d.call("leave the window working", lambda: setattr(d.app, "working", True))

    with pytest.raises(ScenarioError, match="left working"):
        driver.run(scenario)
    driver.app.working = False


def test_a_window_free_again_passes(driver):
    def scenario(d):
        yield d.call("work, then stop", lambda: setattr(d.app, "working", True))
        yield d.call("done", lambda: setattr(d.app, "working", False))

    driver.run(scenario)
