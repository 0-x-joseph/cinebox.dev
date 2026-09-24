import unittest


def load_tests(loader, standard_tests, pattern):
    suite = unittest.TestSuite()
    from . import block, follow

    suite.addTests(loader.loadTestsFromModule(follow))
    suite.addTests(loader.loadTestsFromModule(block))
    return suite
