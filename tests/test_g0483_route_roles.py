"""G-0483 C (Q-1219): the roles of a route match what the helper can do (docs/panel.md, routeplatform.NO_READ_ONLY)."""
import unittest

from umwayi import routeplatform, routetable

READER_ROLES = ("reviewer", "guide", "tester")


class RouteRolesTests(unittest.TestCase):
    def test_a_helper_with_no_read_only_word_is_a_builder_only(self):
        for name in routeplatform.NO_READ_ONLY:
            self.assertEqual(routetable.ROUTES[name].roles, ("builder",), name)

    def test_every_other_route_that_lists_a_reader_role_can_start_as_a_reader(self):
        for name, route in routetable.ROUTES.items():
            readers = [x for x in route.roles if x in READER_ROLES]
            if name in routeplatform.NO_READ_ONLY:
                self.assertEqual(readers, [], name)
            elif name not in routeplatform.SKIPPED:
                self.assertTrue(readers, name)

    def test_hermes_is_builder_only(self):
        self.assertEqual(routetable.ROUTES["hermes"].roles, ("builder",))


if __name__ == "__main__":
    unittest.main()
