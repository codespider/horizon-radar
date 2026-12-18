"""Repo-wide pytest hooks."""

import os

import pytest


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    """With REQUIRE_DB_TESTS=1 (set in CI) a Postgres test that skipped because
    TEST_DATABASE_URL is missing fails instead, so the suite cannot go green
    without actually exercising the database."""
    outcome = yield
    report = outcome.get_result()
    if (
        os.environ.get("REQUIRE_DB_TESTS")
        and report.skipped
        and "TEST_DATABASE_URL" in str(report.longrepr)
    ):
        report.outcome = "failed"
        report.longrepr = "Postgres test skipped, but REQUIRE_DB_TESTS is set: TEST_DATABASE_URL is missing"
