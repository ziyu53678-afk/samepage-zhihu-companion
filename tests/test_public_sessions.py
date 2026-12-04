import http.cookiejar
import json
import sqlite3
import threading
import unittest
import urllib.request
from unittest.mock import patch

import server


class PublicSessionIsolationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.seen_keys=[]
        def fake_reply(text,intent,context,preferences,history=(),memories=(),zhihu_results=(),record_succeeded=False,api_key=None):
            cls.seen_keys.append(api_key)
            return "测试书友回复","test-model"
        cls.model_patch=patch.object(server,"generate_reply",side_effect=fake_reply)
        cls.model_patch.start()
        cls.http=server.ThreadingHTTPServer(("127.0.0.1",0),server.Handler)
        cls.thread=threading.Thread(target=cls.http.serve_forever,daemon=True);cls.thread.start()
        cls.base=f"http://127.0.0.1:{cls.http.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.http.shutdown();cls.http.server_close();cls.thread.join(timeout=3);cls.model_patch.stop()

    def make_client(self):
        jar=http.cookiejar.CookieJar()
        return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar)),jar

    def request(self,op,path,data=None,headers=None,method=None,https_proxy=False):
        req_headers={"Content-Type":"application/json"} if data is not None else {}
        req_headers.update(headers or {})
        if https_proxy:req_headers["X-Forwarded-Proto"]="https"
        raw=json.dumps(data,ensure_ascii=False).encode() if data is not None else None
        req=urllib.request.Request(self.base+path,data=raw,headers=req_headers,method=method)
        with op.open(req,timeout=5) as response:return json.load(response)

    def test_visitors_have_separate_preferences_notes_and_model_keys(self):
        secure_client,secure_jar=self.make_client()
        self.request(secure_client,"/api/state",https_proxy=True)
        secure_user=next(c.value.split(".")[0] for c in secure_jar if c.name=="samepage_session")
        self.assertTrue(any(c.secure for c in secure_jar))
        a,jar_a=self.make_client();b,jar_b=self.make_client()
        self.request(a,"/api/state");self.request(b,"/api/state")
        user_a=next(c.value.split(".")[0] for c in jar_a if c.name=="samepage_session")
        user_b=next(c.value.split(".")[0] for c in jar_b if c.name=="samepage_session")
        self.assertNotEqual(user_a,user_b)
        self.request(a,"/api/preferences",{"tone":"直接简洁","reply_length":"适中","follow_up_frequency":"较少","reading_interests":"测试兴趣","memory_permission":True,"note_assist_permission":False})
        note=self.request(a,"/api/notes",{"text":"访客甲的私有随记","content_title":"私有文章"})
        state_a=self.request(a,"/api/state");state_b=self.request(b,"/api/state")
        self.assertEqual(state_a["preferences"]["tone"],"直接简洁")
        self.assertNotEqual(state_b["preferences"]["tone"],"直接简洁")
        self.assertEqual([n["note_id"] for n in state_a["notes"]],[note["note_id"]])
        self.assertFalse(any(n["note_id"]==note["note_id"] for n in state_b["notes"]))
        ctx={"title":"演示文章","excerpt":"安全隔离测试","is_demo":True}
        self.request(a,"/api/chat",{"text":"这段让我有感触。","context":ctx,"session_id":"same"},{"X-DeepSeek-API-Key":"key-a"})
        self.request(b,"/api/chat",{"text":"这段让我有感触。","context":ctx,"session_id":"same"},{"X-DeepSeek-API-Key":"key-b"})
        self.assertEqual(self.__class__.seen_keys[-2:], ["key-a","key-b"])
        denied=self.request(b,"/api/notes/"+note["note_id"],method="DELETE")
        self.assertFalse(denied["deleted"])
        self.request(a,"/api/notes/"+note["note_id"],method="DELETE")
        with server.connect() as db:
            for user in (user_a,user_b,secure_user):
                db.execute("DELETE FROM messages WHERE user_id=?",(user,))
                db.execute("DELETE FROM decisions WHERE user_id=?",(user,))
                db.execute("DELETE FROM notes WHERE user_id=?",(user,))
                db.execute("DELETE FROM memories WHERE user_id=?",(user,))
                db.execute("DELETE FROM preferences WHERE user_id=?",(user,))

    def test_zhihu_open_api_uses_the_callers_secret(self):
        class Response:
            def __enter__(self):return self
            def __exit__(self,*args):return False
            def read(self):return json.dumps({"Code":0,"Message":"success","Data":{"Items":[{"Title":"文章标题","AuthorName":"作者","ContentText":"真实摘录","Url":"https://www.zhihu.com/question/1","ContentID":"q-1"}]}}).encode()
        captured={}
        def fake_urlopen(request,timeout):captured.update(url=request.full_url,headers=request.headers,timeout=timeout);return Response()
        with patch.object(server,"urlopen",side_effect=fake_urlopen):
            result=server.zhihu_search("阅读陪伴",3,"visitor-secret")
        self.assertTrue(result["ok"])
        self.assertEqual(result["results"][0]["content_id"],"q-1")
        self.assertEqual(captured["headers"]["Authorization"],"Bearer visitor-secret")
        with patch.object(server,"ZHIHU_CLI",server.ROOT/"missing-cli"):
            self.assertEqual(server.zhihu_search("阅读",1)["code"],"ACCESS_SECRET_REQUIRED")
