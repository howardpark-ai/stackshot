"""`uv run --locked --only-group tests pytest tests/<name>_scenario.py` (or `pytest` for every suite, `-k` for some).
A suite runs as `tests/suitemap.py run <name>` runs it (tests/_pytest_suites.py)."""
import pytest

import suitemap
from _pytest_suites import SUITE_FILE_RE, Quiet, SuiteItem


class SuiteFile(pytest.File):
    def collect(self):
        yield SuiteItem.from_parent(self, name=SUITE_FILE_RE.match(self.path.name).group(1), run=self.config.suite_run)


def pytest_addoption(parser):
    parser.addoption("--suite-timeout", type=int, default=600, help="seconds one suite gets (default 600)")


def pytest_configure(config):
    entries, problems = suitemap.read_quarantine()
    if problems:
        raise pytest.UsageError("; ".join(problems))
    config.suite_run = suitemap.SuiteRun(config.getoption("--suite-timeout"), entries)
    config.pluginmanager.register(Quiet())


def pytest_pycollect_makemodule(module_path, parent):
    """a suite or a browser check is a script: it is run, never imported"""
    if SUITE_FILE_RE.match(module_path.name):
        return SuiteFile.from_parent(parent, path=module_path)


def pytest_sessionfinish(session):
    run = getattr(session.config, "suite_run", None)
    if run is not None:
        run.summarize()
