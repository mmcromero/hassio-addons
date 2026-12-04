"""Run the existing unittest suite inside one pytest-discoverable test."""
import importlib
import unittest


def test_universal_consumer_suite():
    module = importlib.import_module("universal_consumer_test")
    case = module.UniversalConsumerTests
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(case)
    result = unittest.TestResult()
    suite.run(result)
    expected = len(unittest.defaultTestLoader.getTestCaseNames(case))
    details = "\n".join(f"{test}: {trace}" for test, trace in result.failures + result.errors)
    assert result.testsRun == expected, f"expected {expected}, ran {result.testsRun}"
    assert not result.skipped, f"skipped tests: {result.skipped}"
    assert result.wasSuccessful(), details
    print(f"UNIVERSAL_CONSUMER_TESTS={result.testsRun} PASS")
