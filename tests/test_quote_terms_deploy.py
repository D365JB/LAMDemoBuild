import ast
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "provision"))
from deploy_quote_terms import patch_extension


class QuoteTermsDeploymentTests(unittest.TestCase):
    def test_patch_preserves_live_main_and_every_other_extension(self):
        modules = {"s1b.py": "LIVE change-order guard, not stale source",
                   "s3.py": "LIVE service pricing", "zz_quote_terms.py": "old quote rule"}
        prefix, suffix = "# live-only main fixes\n", "\n# original extension loader and startup\n"
        original = prefix + "_EXT_SRC = " + repr(modules) + "\n" + suffix
        updated, count = patch_extension(original, "NEW_RULE = True\n")
        bundle = ast.literal_eval(ast.parse(updated).body[0].value)
        self.assertEqual(count, 3)
        self.assertEqual(bundle, {**modules, "zz_quote_terms.py": "NEW_RULE = True\n"})
        self.assertTrue(updated.startswith(prefix))
        self.assertTrue(updated.endswith(suffix))

    def test_unrecognized_or_invalid_code_is_rejected_before_publication(self):
        for original in ("# no bundle", "_EXT_SRC = {}\n_EXT_SRC = {}\n", "_EXT_SRC = 'not a bundle'\n",
                         "_EXT_SRC = {}; OTHER = True\n"):
            with self.subTest(source=original), self.assertRaises(RuntimeError):
                patch_extension(original, "NEW_RULE = True\n")
        with self.assertRaises(SyntaxError):
            patch_extension("_EXT_SRC = {}\n", "def broken(")


if __name__ == "__main__":
    unittest.main()
