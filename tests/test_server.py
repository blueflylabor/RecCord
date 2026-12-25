import http.client
import json
import tempfile
import threading
import unittest
from pathlib import Path

from reccord.server import LocalServer
from reccord.service import Service
from tests.test_archive import MID, package


class LocalServerTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.http = LocalServer(Service(Path(folder.name)))
        self.addCleanup(self.http.server_close)
        self.worker = threading.Thread(target=self.http.serve_forever,args=(0.02,))
        self.worker.start()
        self.addCleanup(self.worker.join)
        self.addCleanup(self.http.shutdown)

    def request(self, route, data=None, headers=None, status=200):
        h = {"X-RecCord": self.http.key, "Origin": self.http.origin}
        h.update(headers or {})
        conn = http.client.HTTPConnection(self.http.host,timeout=5)
        try:
            body = data if isinstance(data,bytes) else json.dumps(data or {}).encode()
            conn.request("POST","/api/"+route,body=body,headers=h)
            result = conn.getresponse()
            raw = result.read()
            self.assertEqual(result.status,status,raw[:200])
            self.assertEqual(result.getheader("Cache-Control"),"no-store")
            return json.loads(raw)
        finally:
            conn.close()

    def test_request_boundaries(self):
        for headers in [{"Origin":"https://unrelated.invalid"},{"Host":"unrelated.invalid"},{"X-RecCord":""}]:
            self.request("overview",headers=headers,status=403)
        self.request("import",b"bad zip",status=400)

    def test_request_flow_and_preview_isolation(self):
        sample = {"X-Library":"demo"}
        self.assertEqual(self.request("overview",headers=sample)["counts"]["total"],10)
        self.assertEqual(self.request("overview")["counts"]["total"],0)
        self.request("import",package().getvalue(),headers=sample,status=400)
        self.request("import",package().getvalue())
        self.request("star",{"id":str(MID),"value":True})
        data = self.request("export",{"format":"json","view":"stars"})
        self.assertEqual([row["id"] for row in data],[str(MID)])
        self.assertEqual(self.request("search",{"q":"你好"})["total"],1)
        self.assertEqual(self.request("overview",headers=sample)["counts"]["stars"],3)
        self.request("backup")
        self.assertEqual(self.request("status")["events"][0]["action"],"手动备份")
