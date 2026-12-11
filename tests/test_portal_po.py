import ast
import base64
import datetime as dt
import io
import json
import logging
import pathlib
import queue
import re
import unittest
import urllib.parse
from unittest.mock import Mock

ROOT = pathlib.Path(__file__).resolve().parents[1]


class PortalPOTests(unittest.TestCase):
    def setUp(self):
        source = (ROOT / "integration" / "ext" / "portal.py").read_text(encoding="utf-8-sig")
        names = {"_pt_s", "_pt_po_document", "pt_submit_po", "_pt_post"}
        nodes = [node for node in ast.parse(source).body
                 if isinstance(node, ast.FunctionDef) and node.name in names
                 or isinstance(node, ast.Assign) and any(
                     isinstance(t, ast.Name) and t.id in {"PT_DOCUMENT_MAX", "PT_DOCUMENT_TYPES"} for t in node.targets)]
        self.calls = []
        self.contact = {"fullname": "Demo Buyer", "emailaddress1": "buyer@example.test"}
        self.acct = {"accountid": "account", "name": "Demo Customer"}
        self.env = {"base64": base64, "dt": dt, "json": json, "logging": logging, "re": re,
                    "urllib": urllib, "dv": self.dv, "_q": self.query,
                    "_pt_partner_ids": lambda account: {"1001": {"msdyn_name": "Sold-to"}},
                    "BOOKING": {"Received": 0}, "CHANNEL": {"Portal": 1}, "WORK": queue.Queue(),
                    "new_log": Mock(return_value={"lam_integrationlogid": "log"}),
                    "_pt_session": lambda h: "contact", "_pt_contact": lambda cid: (self.contact, self.acct),
                    "_pt_reply": lambda h, status, body: (status, body)}
        exec(compile(ast.Module(body=nodes, type_ignores=[]), "portal.py", "exec"), self.env)

    def query(self, path):
        if path.startswith("EntityDefinitions"):
            return [{"ReferencingEntityNavigationPropertyName": "objectid_lam_booking"}]
        return []

    def dv(self, method, path, body=None):
        self.calls.append((method, path, body))
        return {"lam_bookingid": "booking"}

    def submit(self, **kwargs):
        return self.env["pt_submit_po"](self.contact, self.acct, "4500099501", 48250, "USD", "1001", "Net 30", "EXW", "", **kwargs)

    def document(self, data=b"demo document", name="PO.pdf"):
        return {"name": name, "body": base64.b64encode(data).decode()}

    def post(self, payload, length=None):
        raw = json.dumps(payload).encode()
        handler = Mock(headers={"Content-Length": str(len(raw) if length is None else length)}, rfile=io.BytesIO(raw))
        return self.env["_pt_post"](handler, urllib.parse.urlparse("/portal/api/po"))

    def test_quote_and_document_are_saved_before_intake_is_queued(self):
        document = self.document()
        self.submit(quote_ref="400129_v1", document=document)
        booking, annotation = self.calls
        self.assertEqual(booking[2]["lam_poquoteref"], "400129_v1")
        self.assertEqual(json.loads(booking[2]["lam_poextract"])["quoteRef"], "400129_v1")
        self.assertEqual(annotation[:2], ("POST", "annotations"))
        self.assertEqual(annotation[2]["objectid_lam_booking@odata.bind"], "/lam_bookings(booking)")
        self.assertEqual(annotation[2]["documentbody"], document["body"])
        self.assertEqual(annotation[2]["mimetype"], "application/pdf")
        self.assertEqual(self.env["WORK"].get_nowait()["id"], "log")

    def test_header_only_submission_still_works(self):
        self.submit()
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(json.loads(self.calls[0][2]["lam_poextract"])["quoteRef"], "")
        self.assertEqual(self.calls[0][2]["lam_poquoteref"], None)
        self.env["new_log"].assert_called_once()

    def test_document_types_and_exact_size_limit(self):
        validate = self.env["_pt_po_document"]
        for name in ["PO.PDF", "PO.doc", "PO.docx", "PO.xls", "PO.xlsx", "PO.txt"]:
            with self.subTest(name=name):
                self.assertEqual(validate(self.document(name=name))["filename"], name)
        maximum = self.env["PT_DOCUMENT_MAX"]
        self.assertIsNotNone(validate(self.document(b"x" * maximum)))
        with self.assertRaises(ValueError):
            validate(self.document(b"x" * (maximum + 1)))

    def test_invalid_uploads_are_rejected_before_records_are_created(self):
        for document in [[], self.document(b""), self.document(name="../PO.pdf"), self.document(name="PO.exe"),
                         {"name": "PO.pdf", "body": "not base64!"}, self.document(name="x" * 201 + ".pdf")]:
            with self.subTest(document_type=type(document)):
                with self.assertRaises(ValueError):
                    self.submit(document=document)
                self.assertEqual(self.calls, [])
                self.env["new_log"].assert_not_called()

    def test_failed_attachment_does_not_leave_an_unretryable_po_or_queue_intake(self):
        def fail_upload(method, path, body=None):
            self.calls.append((method, path, body))
            if path == "annotations":
                raise RuntimeError("Storage unavailable")
            return {"lam_bookingid": "booking"}

        self.env["dv"] = fail_upload
        with self.assertLogs(level="ERROR"), self.assertRaisesRegex(RuntimeError, "Storage unavailable"):
            self.submit(document=self.document())
        self.assertEqual(self.calls[-1][:2], ("DELETE", "lam_bookings(booking)"))
        self.env["new_log"].assert_not_called()
        self.assertTrue(self.env["WORK"].empty())

    def test_po_endpoint_accepts_documents_larger_than_old_request_limit(self):
        status, _ = self.post({"po": "4500099501", "amount": 48250, "quoteRef": " 400129_v1 ",
                               "document": self.document(b"x" * 65536)})
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(self.calls[0][2]["lam_poextract"])["quoteRef"], "400129_v1")
        self.assertEqual(len(base64.b64decode(self.calls[1][2]["documentbody"])), 65536)

    def test_po_endpoint_returns_explicit_validation_errors(self):
        for payload, length, expected in [
            ({}, 6 * 1024 * 1024 + 1, 413),
            ([], None, 400),
            ({"po": "4500099501", "amount": 10, "document": self.document(name="PO.exe")}, None, 400),
            ({"po": "4500099501", "amount": 10, "quoteRef": "x" * 101}, None, 400),
        ]:
            with self.subTest(expected=expected):
                status, body = self.post(payload, length)
                self.assertEqual(status, expected)
                self.assertIn("error", body)
                self.assertEqual(self.calls, [])


if __name__ == "__main__":
    unittest.main()
