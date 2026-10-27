import unittest


def load_tests(loader, standard_tests, pattern):
    suite = unittest.TestSuite()
    from . import block, follow, test_refactor, test_security

    suite.addTests(loader.loadTestsFromModule(follow))
    suite.addTests(loader.loadTestsFromModule(block))
    suite.addTests(loader.loadTestsFromModule(test_security))
    suite.addTests(loader.loadTestsFromModule(test_refactor))
    return suite
