"""The scenario suites as pytest items: one suite, one item, one process through tests/run-suite. A suite is a script, so
pytest never imports it. `tests/suitemap.py run` (what CI runs) and `pytest <suite file>` (tests/conftest.py) both come here;
what running one suite means (its time limit, the rerun, the quarantine, the skip rule) is suitemap.py's `SuiteRun`."""
import os
import re

import pytest

SUITE_FILE_RE = re.compile(r"(\w+?)(?:_scenario|(?<=_check))\.py$")   # the name tests/run-suite takes


class SuiteFailed(Exception):
    pass


class SuiteItem(pytest.Item):
    def __init__(self, *, run, **kw):
        super().__init__(**kw)
        self.run = run

    def runtest(self):
        # a suite inherits the environment; what pytest adds to it for the test in hand is no part of it
        os.environ.pop("PYTEST_CURRENT_TEST", None)
        os.environ.pop("PYTEST_VERSION", None)
        try:
            outcome = self.run.one(self.name)
        except SystemExit as e:   # a CI cancel: run_suite has stopped the suite, and pytest would read SystemExit as one failed test
            pytest.exit(f"{self.name}: cancelled", returncode=e.code)
        if outcome == "quarantined":
            pytest.xfail("failed, and is quarantined: it does not fail the run")
        if outcome == "failed":
            raise SuiteFailed(self.name)

    def repr_failure(self, excinfo, style=None):
        if isinstance(excinfo.value, SuiteFailed):
            return f"suite {self.name} failed (its output is above)"
        return super().repr_failure(excinfo, style)

    def reportinfo(self):
        return self.path, None, self.name


class Quiet:
    """the suites print their own lines, and a `::error::` line must start its line: no progress characters between them"""

    def pytest_report_teststatus(self, report):
        if report.when == "call":
            return "xfailed" if hasattr(report, "wasxfail") else report.outcome, "", ""


class Named(Quiet):
    """the items are the named suites, in the order named, a name given twice twice; a name with no file fails in run-suite"""

    def __init__(self, run, names):
        self.run, self.names = run, names

    def pytest_collection(self, session):
        session.items = [SuiteItem.from_parent(session, name=n, nodeid=f"tests/{n}_scenario.py", run=self.run) for n in self.names]
        session.testscollected = len(session.items)
        return True


def run_named(run, names, root):
    """pytest's exit code for the named suites. No ini file, no conftest and no options or plugins from the environment (a
    `--collect-only` there would exit 0 having run nothing): the run is the same in any tree and from any shell."""
    for var in ("PYTEST_ADDOPTS", "PYTEST_PLUGINS"):
        os.environ.pop(var, None)
    return int(pytest.main(["-q", "-s", "-p", "no:cacheprovider", "--noconftest", "-c", os.devnull, "--rootdir", root], plugins=[Named(run, names)]))
