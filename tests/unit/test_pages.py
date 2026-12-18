import unittest
from dataclasses import replace

from careful_update.pages import compare, describe

BODY = b"""<html><head><title>Shop &amp; more</title><link rel='stylesheet' href='a.css'></head>
<body><form></form><FORM></FORM><script></script></body></html>"""


class DescribeTest(unittest.TestCase):
    def test_counts_what_is_in_the_page(self):
        page = describe(200, BODY)
        self.assertEqual((page.forms, page.scripts, page.stylesheets, page.errors), (2, 1, 1, 0))
        self.assertEqual(page.title, "Shop & more")
        self.assertTrue(page.complete)

    def test_sees_php_messages_and_the_wordpress_error_screen(self):
        for text in (b"<b>Warning</b>: Undefined variable", b'<div class="wp-die-message">Errore critico'):
            self.assertEqual(describe(200, BODY + text).errors, 1, text)

    def test_a_post_about_errors_is_not_an_error(self):
        self.assertEqual(describe(200, b"<p>How to fix a fatal error or a critical error</p>").errors, 0)


class CompareTest(unittest.TestCase):
    before = replace(describe(200, BODY), size=1000, scripts=8, stylesheets=6)

    def assert_problem(self, expected, **changes):
        problems = compare(self.before, replace(self.before, **changes))
        self.assertEqual(len(problems), 1, problems)
        self.assertIn(expected, problems[0])

    def test_each_regression_is_named(self):
        self.assert_problem("status 200 -> 500", status=500)
        self.assert_problem("status 200 -> no answer", status=0, size=0, complete=False)
        self.assert_problem("blank or cut short", complete=False)
        self.assert_problem("less than half the size", size=499)
        self.assert_problem("PHP error", errors=1)
        self.assert_problem("forms 2 -> 1", forms=1)
        self.assert_problem("scripts 8 -> 3", scripts=3)
        self.assert_problem("stylesheets 6 -> 2", stylesheets=2)
        self.assert_problem("title", title="Not found")

    def test_normal_differences_are_accepted(self):
        after = replace(self.before, size=700, scripts=6, stylesheets=8, forms=3)
        self.assertEqual(compare(self.before, after), [])

    def test_problems_that_were_already_there_are_not_blamed_on_the_update(self):
        broken = replace(self.before, status=500, complete=False, errors=2)
        self.assertEqual(compare(broken, broken), [])
