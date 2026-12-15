import pathlib
import subprocess
import sys
import unittest
import tempfile
import urllib.error
from unittest.mock import Mock, patch

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "provision"))
import webresource_release as release
from provision_app import PRESENTER_URL, presenter_sitemap
import upload_wr

ORG = "https://forge-lam.crm.dynamics.com"


class WebResourceReleaseTests(unittest.TestCase):
    def test_dependent_pages_and_helpers_are_always_published_together(self):
        names = release.release_names(["lam_/html/tell_content.js", "lam_/html/gap_zzz_fix1_evidence.html"])
        self.assertEqual(set(names), set.union(*release.BUNDLES))
        self.assertEqual(set(release.release_names(["lam_/html/gap_s1a.html"])), {
            "lam_/html/gap_s1a.html", "lam_/html/gap_zzz_fix1_evidence.html", "lam_/html/proposal_evidence.js"})
        self.assertEqual(release.release_names(["lam_/html/commandcenter.html"]), ["lam_/html/commandcenter.html"])

    @patch.object(release.subprocess, "run")
    def test_old_checkouts_are_rejected_before_tests_or_uploads(self, run):
        run.side_effect = [Mock(stdout="old\n"), Mock(stdout="current\trefs/heads/main\n")]
        with self.assertRaisesRegex(RuntimeError, "stale source"):
            release.validate_source(ORG, ["lam_/html/presenter.html"])
        self.assertEqual(run.call_count, 2)

    @patch.object(release.subprocess, "run")
    def test_uncommitted_release_files_are_rejected(self, run):
        run.side_effect = [Mock(stdout="current\n"), Mock(stdout="current\trefs/heads/main\n"),
                           Mock(stdout=" M webresources/lam_/html/presenter.html\n")]
        with self.assertRaisesRegex(RuntimeError, "uncommitted"):
            release.validate_source(ORG, ["lam_/html/presenter.html"])
        self.assertEqual(run.call_count, 3)

    @patch.object(release.subprocess, "run")
    def test_failed_storyline_or_evidence_tests_stop_publication(self, run):
        run.side_effect = [Mock(stdout="current\n"), Mock(stdout="current\trefs/heads/main\n"),
                           Mock(stdout=""), Mock(), subprocess.CalledProcessError(1, ["node", "--test"])]
        with self.assertRaises(subprocess.CalledProcessError):
            release.validate_source(ORG, ["lam_/html/presenter.html"])
        self.assertEqual(run.call_args.args[0],
                         ["node", "--test", "tests/presenter.test.js", "tests/evidence.test.js"])

    def test_navigation_refreshes_both_presenter_links_and_preserves_every_other_byte(self):
        old = "$webresource:lam_/html/presenter.html"
        xml = f'<SiteMap><SubArea Id="sales" Url="{old}" /><SubArea Id="service" Url="{old}" />' \
              '<SubArea Id="field" Url="$webresource:hso_/html/presenter/s5_presenter.html" /></SiteMap>'
        updated = presenter_sitemap(xml)
        self.assertEqual(updated, xml.replace(old, PRESENTER_URL))
        self.assertEqual(presenter_sitemap(updated), updated)
        with self.assertRaisesRegex(RuntimeError, "no Presenter entry"):
            presenter_sitemap('<SiteMap><SubArea Url="/other" /></SiteMap>')

    def run_upload(self, conflict=False, readback="bmV3", race=False):
        api = Mock(base="https://example.test/api/data/v9.2/", token="test-token")
        def call(method, path, body=None, **kwargs):
            if "RetrieveUnpublished" in path:
                return {"content": "conflicting-edit" if conflict else "old"}
            if path.startswith("webresourceset?"):
                return {"value": [{"webresourceid": "resource", "content": "old", "@odata.etag": 'W/"1"'}]}
            if path.endswith("?$select=content"):
                return {"content": readback}
            return {}
        api.call.side_effect = call
        with tempfile.TemporaryDirectory() as directory:
            pathlib.Path(directory, "fixture.js").write_bytes(b"new")
            with patch.object(upload_wr, "WR_DIR", directory), patch.object(upload_wr, "validate_source"), \
                    patch.object(upload_wr, "Api", return_value=api), \
                    patch.object(sys, "argv", ["upload_wr.py", "--org", ORG, "fixture.js"]), \
                    patch.object(upload_wr.urllib.request, "urlopen") as request:
                if race:
                    request.side_effect = urllib.error.HTTPError("https://example.test", 412, "Changed", {}, None)
                try:
                    upload_wr.main()
                finally:
                    self.upload_api, self.upload_request = api, request

    def test_conflicting_unpublished_edits_stop_before_any_write(self):
        with self.assertRaisesRegex(RuntimeError, "unpublished edits"):
            self.run_upload(conflict=True)
        self.upload_request.assert_not_called()
        self.assertFalse(any(call.args[0] != "GET" for call in self.upload_api.call.call_args_list))

    def test_concurrent_changes_are_not_overwritten_or_published(self):
        with self.assertRaises(urllib.error.HTTPError):
            self.run_upload(race=True)
        request = self.upload_request.call_args.args[0]
        self.assertEqual(request.get_header("If-match"), 'W/"1"')
        self.assertFalse(any(call.args[1] == "PublishXml" for call in self.upload_api.call.call_args_list))

    def test_incorrect_published_readback_is_an_error_not_success(self):
        with self.assertRaisesRegex(RuntimeError, "Published readback did not match"):
            self.run_upload(readback="wrong")


if __name__ == "__main__":
    unittest.main()
