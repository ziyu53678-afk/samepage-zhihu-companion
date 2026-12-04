"""SamePage demo server. Runs with only Python's standard library."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlencode, urlparse
import json, os, sqlite3, uuid
import re
import subprocess
import hmac, hashlib, secrets, time
from http.cookies import SimpleCookie
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from agent.companion import generate_reply

ROOT = Path(__file__).parent
DEFAULT_DB = ROOT.parent.parent / "work" / "samepage.sqlite3"
DB = Path(os.getenv("DATABASE_PATH",str(DEFAULT_DB)))
DB.parent.mkdir(parents=True,exist_ok=True)
if os.name=="nt": DEFAULT_ZHIHU_CLI=Path.home()/"AppData"/"Local"/"zhihu-cli"/"current"/"zhihu-cli.exe"
elif os.uname().sysname=="Darwin": DEFAULT_ZHIHU_CLI=Path.home()/"Library"/"Application Support"/"zhihu-cli"/"current"/"zhihu-cli"
else: DEFAULT_ZHIHU_CLI=Path(os.getenv("XDG_DATA_HOME",str(Path.home()/".local"/"share")))/"zhihu-cli"/"current"/"zhihu-cli"
ZHIHU_CLI = Path(os.getenv("ZHIHU_CLI", str(DEFAULT_ZHIHU_CLI)))
def load_session_secret():
    configured=os.getenv("APP_SESSION_SECRET")
    if configured: return configured
    secret_file=DB.parent/".session-secret"
    if secret_file.exists(): return secret_file.read_text(encoding="utf-8").strip()
    value=secrets.token_urlsafe(48)
    secret_file.write_text(value,encoding="utf-8")
    try: secret_file.chmod(0o600)
    except OSError: pass
    return value

APP_SECRET = load_session_secret()

def connect():
    db = sqlite3.connect(DB)
    db.row_factory = sqlite3.Row
    return db

with connect() as db:
    db.executescript("""
    CREATE TABLE IF NOT EXISTS preferences(user_id TEXT PRIMARY KEY, tone TEXT, reply_length TEXT, follow_up_frequency TEXT, memory_permission INTEGER, reading_interests TEXT DEFAULT '', note_assist_permission INTEGER DEFAULT 0);
    CREATE TABLE IF NOT EXISTS messages(id TEXT PRIMARY KEY, user_id TEXT, role TEXT, content TEXT, session_id TEXT, content_id TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE IF NOT EXISTS notes(note_id TEXT PRIMARY KEY, user_id TEXT, content_id TEXT, source_message_ids TEXT, original_text TEXT, note_text TEXT, record_mode TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP, memory_permission INTEGER, content_url TEXT DEFAULT '', content_title TEXT DEFAULT '');
    CREATE TABLE IF NOT EXISTS memories(id TEXT PRIMARY KEY, user_id TEXT, text TEXT, memory_permission INTEGER DEFAULT 1);
    CREATE TABLE IF NOT EXISTS decisions(id TEXT PRIMARY KEY, user_id TEXT, message_id TEXT, session_id TEXT, decision_json TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP);
    """)
    preference_columns={row[1] for row in db.execute("PRAGMA table_info(preferences)")}
    if "reading_interests" not in preference_columns: db.execute("ALTER TABLE preferences ADD COLUMN reading_interests TEXT DEFAULT ''")
    if "note_assist_permission" not in preference_columns: db.execute("ALTER TABLE preferences ADD COLUMN note_assist_permission INTEGER DEFAULT 0")
    message_columns={row[1] for row in db.execute("PRAGMA table_info(messages)")}
    if "user_id" not in message_columns: db.execute("ALTER TABLE messages ADD COLUMN user_id TEXT DEFAULT 'reader-01'")
    if "session_id" not in message_columns: db.execute("ALTER TABLE messages ADD COLUMN session_id TEXT")
    if "content_id" not in message_columns: db.execute("ALTER TABLE messages ADD COLUMN content_id TEXT")
    note_columns={row[1] for row in db.execute("PRAGMA table_info(notes)")}
    if "content_url" not in note_columns: db.execute("ALTER TABLE notes ADD COLUMN content_url TEXT DEFAULT ''")
    if "content_title" not in note_columns: db.execute("ALTER TABLE notes ADD COLUMN content_title TEXT DEFAULT ''")
    memory_columns={row[1] for row in db.execute("PRAGMA table_info(memories)")}
    if "user_id" not in memory_columns: db.execute("ALTER TABLE memories ADD COLUMN user_id TEXT DEFAULT 'reader-01'")
    decision_columns={row[1] for row in db.execute("PRAGMA table_info(decisions)")}
    if "user_id" not in decision_columns: db.execute("ALTER TABLE decisions ADD COLUMN user_id TEXT DEFAULT 'reader-01'")
    db.execute("CREATE INDEX IF NOT EXISTS messages_by_session ON messages(user_id,session_id,created_at)")
    db.execute("CREATE INDEX IF NOT EXISTS decisions_by_session ON decisions(user_id,session_id,created_at)")

STRATEGIES = {
 "随口感慨": "自然承接", "分享感受": "情绪共鸣", "观点讨论": "观点交换", "自由倾诉": "倾听",
 "辅助表达": "辅助表达", "内容提问": "内容解释", "社区探索": "社区连接", "记录需求": "即时记录", "结束交流": "静默陪伴"
}
INTENT_RULES = {
 "记录需求": ("帮我记", "记一下", "记下来", "保存这句", "记录一下", "把这段记"),
 "结束交流": ("先继续看", "我先走了", "回头再聊", "不聊了", "继续读书"),
 "社区探索": ("知乎上", "知乎网友", "知乎用户", "其他读者", "大家怎么看", "社区怎么看", "别人怎么想"),
 "内容提问": ("什么意思", "怎么理解", "为什么", "指的是", "这句话说什么", "这段在说"),
 "辅助表达": ("不知道怎么说", "怎么形容", "说不清", "帮我梳理", "组织一下语言"),
 "自由倾诉": ("想起以前", "以前的事", "跟你说说", "我经历过", "我一直记得"),
 "分享感受": ("难过", "开心", "感动", "心酸", "有共鸣", "被理解", "触动", "喜欢"),
 "观点讨论": ("我不认同", "我觉得", "怎么看", "观点", "不太同意", "换个角度")
}
def classify(s):
    intents=[name for name,terms in INTENT_RULES.items() if any(term in s for term in terms)]
    return intents or ["随口感慨"]

def extract_note_text(text, previous_messages=(), selected_text=""):
    m=re.search(r"(?:帮我)?(?:记一下|记下来|记录一下|保存一下)[：:\s]*(.*)$",text)
    if m:
        candidate=m.group(1).strip().strip("，,。.!！?？吧啊呀呢 ")
        referential=any(x in candidate for x in ("刚才的话","刚刚那句","刚刚的话","上面那段","前面那句"))
        prefix=text[:m.start()].strip("，,。.!！?？ ")
        if candidate and not referential: return candidate
        if len(prefix)>=5: return prefix
    if any(x in text for x in ("刚才的话","刚刚那句","刚刚的话","上面那段","前面那句")) or m:
        prior=next((m.get("content","").strip() for m in reversed(previous_messages) if m.get("role")=="user" and m.get("content","").strip()),"")
        return prior or selected_text.strip() or text.strip()
    # Preserve a substantive phrase that precedes an inline save request.
    stripped=re.sub(r"(?:，|,)?\s*(?:对[，,]?\s*)?(?:帮我)?(?:记一下|记下来|记录一下)[吧啊。！!]*$","",text).strip()
    return stripped or selected_text.strip() or text.strip()

def extract_note_source(text, previous_messages=(), selected_text=""):
    marker=re.search(r"(?:帮我)?(?:记一下|记下来|记录一下|保存一下)[：:\s]*(.*)$",text)
    if marker:
        candidate=marker.group(1).strip()
        explicit_delimiter=text[marker.start():marker.start()+len(text[marker.start():])-len(marker.group(1))].rstrip().endswith(("：",":"))
        if explicit_delimiter and candidate: return candidate,None
        if re.fullmatch(r"(?:吧|啊|呀|呢|啦)[。！!？?]*",candidate): candidate=""
        referential=any(x in candidate for x in ("刚才的话","刚刚那句","刚刚的话","上面那段","前面那句"))
        prefix=text[:marker.start()].strip("，,。.!！?？ ")
        if candidate and not referential: return candidate,None
        if len(prefix)>=5: return prefix,None
        if referential or not candidate:
            prior=next((item for item in reversed(previous_messages) if item.get("role")=="user" and item.get("content","").strip()),None)
            if prior: return prior["content"].strip(),prior.get("id")
            if selected_text.strip(): return selected_text.strip(),None
    return extract_note_text(text,previous_messages,selected_text),None

def context(data=None):
    data=data if isinstance(data,dict) else {}
    return {"title":str(data.get("title") or "未选择知乎文章")[:300],"author":str(data.get("author") or "")[:200],"section":"知乎文章","quote":str(data.get("selected_text") or data.get("excerpt") or "")[:5000],"excerpt":str(data.get("excerpt") or "")[:7000],"content_id":str(data.get("content_id") or "")[:200],"url":str(data.get("url") or "")[:1000],"is_demo":bool(data.get("is_demo",False))}

def normalize_zhihu_results(payload,count):
    if isinstance(payload,dict) and payload.get("Code") not in (None,0,"0"):
        upstream_code=payload.get("Code")
        message=str(payload.get("Message") or "")
        if str(upstream_code)=="30002" or "quota exceeded" in message.lower() or "额度" in message:
            return {"ok":False,"code":"QUOTA_EXCEEDED","message":"知乎搜索额度已用完，额度恢复后可以继续搜索。"}
        return {"ok":False,"code":"SEARCH_FAILED","message":"知乎搜索暂时失败，请稍后重试。"}
    rows=payload
    if isinstance(payload,dict):
        for key in ("results","Results","items","Items","data","Data"):
            if key in payload:
                rows=payload[key]; break
    if isinstance(rows,dict):
        for key in ("results","Results","items","Items","list","List"):
            if isinstance(rows.get(key),list): rows=rows[key]; break
    if not isinstance(rows,list): rows=[]
    normalized=[]
    for row in rows[:count]:
        if not isinstance(row,dict): continue
        normalized.append({
            "title":row.get("Title") or row.get("title") or "知乎内容",
            "author":row.get("AuthorName") or row.get("author_name") or row.get("Author") or row.get("author") or "知乎用户",
            "excerpt":row.get("ContentText") or row.get("content_text") or row.get("Summary") or row.get("summary") or row.get("Excerpt") or row.get("excerpt") or "",
            "url":row.get("Url") or row.get("url") or row.get("URL") or "",
            "content_id":str(row.get("ContentID") or row.get("content_id") or ""),
            "content_type":row.get("ContentType") or row.get("content_type") or ""
        })
    return {"ok":True,"results":normalized}

def zhihu_search(query,count=5,access_secret=None):
    if access_secret:
        endpoint="https://developer.zhihu.com/api/v1/content/zhihu_search?"+urlencode({"Query":query,"Count":count})
        request=Request(endpoint,headers={"Authorization":"Bearer "+access_secret,"X-Request-Timestamp":str(int(time.time())),"Content-Type":"application/json"})
        try:
            with urlopen(request,timeout=20) as response: payload=json.loads(response.read().decode("utf-8"))
        except HTTPError as exc:
            if exc.code==401:return {"ok":False,"code":"AUTH_INVALID","message":"知乎 Access Secret 无效。"}
            if exc.code==429:return {"ok":False,"code":"QUOTA_EXCEEDED","message":"知乎搜索额度已用完。"}
            return {"ok":False,"code":"SEARCH_FAILED","message":"知乎搜索暂时失败，请稍后再试。"}
        except (URLError,TimeoutError,OSError,ValueError):
            return {"ok":False,"code":"SEARCH_FAILED","message":"无法连接知乎开放平台。"}
        return normalize_zhihu_results(payload,count)
    if ZHIHU_CLI.is_file():
        try: result=subprocess.run([str(ZHIHU_CLI),"search","zhihu","--query",query,"--count",str(count)],capture_output=True,text=True,timeout=45,check=False)
        except subprocess.TimeoutExpired:return {"ok":False,"code":"SEARCH_TIMEOUT","message":"知乎搜索超时，请稍后再试。"}
        except OSError:return {"ok":False,"code":"CLI_UNAVAILABLE","message":"无法启动知乎搜索工具。"}
        try: payload=json.loads(result.stdout or "{}")
        except json.JSONDecodeError: payload={}
        if result.returncode:
            error=payload.get("error",{}) if isinstance(payload,dict) else {}
            code=error.get("code","SEARCH_FAILED") if isinstance(error,dict) else "SEARCH_FAILED"
            return {"ok":False,"code":code,"message":"知乎搜索暂时不可用，请检查授权或额度。"}
        return normalize_zhihu_results(payload,count)
    return {"ok":False,"code":"ACCESS_SECRET_REQUIRED","message":"请在 DeepSeek 配置中填写自己的知乎开放平台 Access Secret 后搜索。"}

class Handler(BaseHTTPRequestHandler):
    def current_user(self):
        if getattr(self,"_user_id",None): return self._user_id
        parsed=SimpleCookie()
        try: parsed.load(self.headers.get("Cookie",""))
        except Exception: pass
        morsel=parsed.get("samepage_session")
        sid,signature=(morsel.value.rsplit(".",1) if morsel and "." in morsel.value else ("",""))
        expected=hmac.new(APP_SECRET.encode(),sid.encode(),hashlib.sha256).hexdigest() if sid else ""
        if sid and hmac.compare_digest(signature,expected):
            self._user_id=sid
        else:
            sid=secrets.token_hex(24)
            signature=hmac.new(APP_SECRET.encode(),sid.encode(),hashlib.sha256).hexdigest()
            self._user_id=sid;self._new_session_cookie=f"samepage_session={sid}.{signature}; Path=/; HttpOnly; SameSite=Lax; Max-Age=2592000"
            if self.headers.get("X-Forwarded-Proto")=="https": self._new_session_cookie += "; Secure"
        with connect() as db:
            db.execute("INSERT OR IGNORE INTO preferences(user_id,tone,reply_length,follow_up_frequency,memory_permission,reading_interests,note_assist_permission) VALUES (?,?,?,?,?,?,?)",(self._user_id,"自然随意","简短","较少",1,"",0))
        return self._user_id
    def send(self, payload, status=200, content_type="application/json; charset=utf-8"):
        body = payload if isinstance(payload, bytes) else json.dumps(payload, ensure_ascii=False).encode()
        self.send_response(status); self.send_header("Content-Type", content_type); self.send_header("Content-Length", str(len(body)))
        if getattr(self,"_new_session_cookie",None): self.send_header("Set-Cookie",self._new_session_cookie)
        self.send_header("Cache-Control","no-store"); self.end_headers(); self.wfile.write(body)
    def body(self): return json.loads(self.rfile.read(int(self.headers.get("Content-Length",0))) or b"{}")
    def do_GET(self):
        user_id=self.current_user()
        path=urlparse(self.path).path
        if path=="/api/model-config":
            self.send({"provider":"DeepSeek","model":os.getenv("DEEPSEEK_MODEL","deepseek-chat"),"configured":bool(os.getenv("DEEPSEEK_API_KEY")),"source":"environment" if os.getenv("DEEPSEEK_API_KEY") else None,"key_storage":"browser-session"}); return
        if path=="/api/state":
            with connect() as db:
                p=dict(db.execute("SELECT * FROM preferences WHERE user_id=?",(user_id,)).fetchone())
                notes=[dict(r) for r in db.execute("SELECT * FROM notes WHERE user_id=? ORDER BY created_at DESC LIMIT 20",(user_id,))]
                messages=[dict(r) for r in db.execute("SELECT id,role,content,session_id,content_id,created_at FROM messages WHERE user_id=? ORDER BY created_at DESC LIMIT 30",(user_id,))]
                decisions=[dict(r) for r in db.execute("SELECT * FROM decisions WHERE user_id=? ORDER BY created_at DESC LIMIT 20",(user_id,))]
            for row in decisions:
                try: row["decision"]=json.loads(row.pop("decision_json"))
                except (ValueError,TypeError): row["decision"]={}
            self.send({"context":context(),"preferences":p,"notes":notes,"messages":messages,"decisions":decisions}); return
        if path=="/health": self.send({"ok":True}); return
        static_root=(ROOT/"static").resolve()
        file=(static_root/("index.html" if path=="/" else path.lstrip("/"))).resolve()
        if not file.is_relative_to(static_root): self.send({"error":"not found"},404); return
        if file.is_file(): self.send(file.read_bytes(),content_type="text/html; charset=utf-8" if file.suffix==".html" else "text/css; charset=utf-8" if file.suffix==".css" else "text/javascript; charset=utf-8"); return
        self.send({"error":"not found"},404)
    def do_POST(self):
        user_id=self.current_user()
        path=urlparse(self.path).path; data=self.body()
        if path=="/api/zhihu/search":
            query=data.get("query","").strip()
            try: count=max(1,min(10,int(data.get("count",5))))
            except (ValueError,TypeError): count=5
            if not query or len(query)>500: self.send({"ok":False,"code":"INVALID_QUERY","message":"请输入 1 到 500 个字符的搜索内容。"},400); return
            result=zhihu_search(query,count,self.headers.get("X-Zhihu-Access-Secret"))
            self.send({"query":query,**result},200 if result["ok"] else 503); return
        if path=="/api/notes":
            text=data.get("text","").strip()
            if not text: self.send({"error":"没有可保存的内容"},400); return
            note_id="note_"+uuid.uuid4().hex[:10]
            with connect() as db:
                p=db.execute("SELECT memory_permission FROM preferences WHERE user_id=?",(user_id,)).fetchone()[0]
                db.execute("INSERT INTO notes(note_id,user_id,content_id,source_message_ids,original_text,note_text,record_mode,memory_permission,content_url,content_title) VALUES(?,?,?,?,?,?,?,?,?,?)",(note_id,user_id,str(data.get("content_id") or "")[:200],json.dumps([data.get("source_message_id")] if data.get("source_message_id") else [],ensure_ascii=False),text,text,data.get("record_mode","original"),p,str(data.get("content_url") or "")[:1000],str(data.get("content_title") or "")[:300]))
            self.send({"ok":True,"note_id":note_id,"note_text":text}); return
        if path=="/api/preferences":
            interests=data.get("reading_interests","")
            if not isinstance(interests,str): interests=""
            interests=interests[:500]
            permission=int(bool(data.get("memory_permission",True)))
            with connect() as db:
                old=db.execute("SELECT memory_permission FROM preferences WHERE user_id=?",(user_id,)).fetchone()[0]
                db.execute("UPDATE preferences SET tone=?,reply_length=?,follow_up_frequency=?,memory_permission=?,reading_interests=?,note_assist_permission=? WHERE user_id=?",(data.get("tone","自然随意"),data.get("reply_length","简短"),data.get("follow_up_frequency","较少"),permission,interests,int(bool(data.get("note_assist_permission",False))),user_id))
                if old and not permission:
                    # Revocation is shared across Companion and Journal Mode; old material stays stored but is no longer retrievable.
                    db.execute("UPDATE notes SET memory_permission=0 WHERE user_id=?",(user_id,))
                    db.execute("UPDATE memories SET memory_permission=0 WHERE user_id=?",(user_id,))
            self.send({"ok":True}); return
        if path=="/api/chat":
            text=data.get("text","").strip()
            if not text: self.send({"error":"请输入一句话"},400); return
            intents=classify(text); ctx=context(data.get("context")); search_result=None
            zhihu_access_secret=self.headers.get("X-Zhihu-Access-Secret")
            session_id=str(data.get("session_id") or "unscoped-"+uuid.uuid4().hex)[:180]
            if "社区探索" in intents:
                query=f"{ctx['title']} {ctx['quote']} {text}".strip()
                search_result=zhihu_search(query,5,zhihu_access_secret)
            with connect() as db:
                p=dict(db.execute("SELECT * FROM preferences WHERE user_id=?",(user_id,)).fetchone())
                uid="msg_"+uuid.uuid4().hex[:10]; db.execute("INSERT INTO messages(id,user_id,role,content,session_id,content_id) VALUES(?,?,?,?,?,?)",(uid,user_id,"user",text,session_id,ctx["content_id"]))
                prior=db.execute("SELECT id,role,content FROM messages WHERE user_id=? AND session_id=? AND id<>? ORDER BY created_at DESC LIMIT 8",(user_id,session_id,uid)).fetchall()
                prior.reverse(); previous=[dict(x) for x in prior]
                memories=[]
                if p["memory_permission"]:
                    terms=[w for w in re.findall(r"[\u4e00-\u9fff]{2,}|[A-Za-z0-9]{2,}",text) if w not in ("帮我记一下","我想聊聊","这段内容")]
                    saved=[dict(r) for r in db.execute("SELECT note_id,note_text,content_id FROM notes WHERE user_id=? AND memory_permission=1 ORDER BY created_at DESC LIMIT 100",(user_id,))]
                    memories=[m for m in saved if any(term in m["note_text"] for term in terms)][:3]
                note_id=None
                note_text=None
                if "记录需求" in intents:
                    note_id="note_"+uuid.uuid4().hex[:10]
                    note_text,source_id=extract_note_source(text,previous,ctx["quote"])
                    db.execute("INSERT INTO notes(note_id,user_id,content_id,source_message_ids,original_text,note_text,record_mode,memory_permission,content_url,content_title) VALUES(?,?,?,?,?,?,?,?,?,?)",(note_id,user_id,ctx["content_id"],json.dumps([source_id or uid],ensure_ascii=False),note_text,note_text,"original",p["memory_permission"],ctx["url"],ctx["title"]))
                result_rows=search_result.get("results",[]) if search_result and search_result.get("ok") else []
                model_reply,model_provider=generate_reply(text,"、".join(intents),ctx,p,previous,memories,result_rows,bool(note_id),api_key=self.headers.get("X-DeepSeek-API-Key"))
                if model_reply:
                    reply=model_reply
                    if "社区探索" in intents and search_result and not search_result.get("ok"):
                        reply += "（这次知乎搜索暂不可用，我先不引用未核实的社区观点。）"
                else:
                    errors={"model_not_configured":"先在顶部配置 DeepSeek API Key，书友就能开始陪你聊。","quota_exceeded":"DeepSeek 额度或余额暂不可用，请检查账户额度后再试。","invalid_api_key":"DeepSeek API Key 无效，请重新配置。","model_unavailable":"DeepSeek 暂时连接不上，请稍后再试。"}
                    reply=errors.get(model_provider,"DeepSeek 暂时连接不上，请稍后再试。")
                aid="msg_"+uuid.uuid4().hex[:10]; db.execute("INSERT INTO messages(id,user_id,role,content,session_id,content_id) VALUES(?,?,?,?,?,?)",(aid,user_id,"assistant",reply,session_id,ctx["content_id"]))
                ask_follow_up=("自由倾诉" in intents or ("观点讨论" in intents and p["follow_up_frequency"]=="较多")) and "结束交流" not in intents and p["follow_up_frequency"]!="较少"
                decision={"intent":intents,"strategy":[STRATEGIES[x] for x in intents],"reply_length":p["reply_length"],"ask_follow_up":ask_follow_up,"retrieve_memory":bool(memories),"search_zhihu":"社区探索" in intents,"save_note":"记录需求" in intents,"model_provider":model_provider}
                db.execute("INSERT INTO decisions(id,user_id,message_id,session_id,decision_json) VALUES(?,?,?,?,?)",("decision_"+uuid.uuid4().hex[:10],user_id,aid,session_id,json.dumps(decision,ensure_ascii=False)))
                pending_note=None
                if p["note_assist_permission"] and not note_id and "结束交流" not in intents and len(text.strip())>=18:
                    pending_note={"text":text,"source_message_id":uid,"content_id":ctx["content_id"],"content_url":ctx["url"]}
            self.send({"user":{"id":uid,"content":text},"assistant":{"id":aid,"content":reply},"intent":intents,"strategy":[STRATEGIES[x] for x in intents],"reply_length":p["reply_length"],"ask_follow_up":ask_follow_up,"retrieve_memory":bool(memories),"related_memories":memories,"model_provider":model_provider,"search_zhihu":bool(search_result and search_result.get("ok")),"zhihu_results":search_result.get("results",[]) if search_result and search_result.get("ok") else [],"zhihu_error":search_result.get("code") if search_result and not search_result.get("ok") else None,"save_note":bool(note_id),"note_id":note_id,"pending_note":pending_note,"decision":decision,"tools":{"get_context":"ok","search_memory":"ok" if memories else "no_match","save_note":"saved" if note_id else "not_called","search_zhihu":"ok" if search_result and search_result.get("ok") else (search_result.get("code","failed") if search_result else "not_called"),"generate_reply":model_provider}}); return
        self.send({"error":"not found"},404)
    def do_DELETE(self):
        user_id=self.current_user()
        path=urlparse(self.path).path
        if path.startswith("/api/notes/"):
            note_id=path.rsplit("/",1)[-1]
            with connect() as db: cursor=db.execute("DELETE FROM notes WHERE note_id=? AND user_id=?",(note_id,user_id))
            self.send({"ok":True,"deleted":cursor.rowcount>0}); return
        self.send({"error":"not found"},404)
    def log_message(self,*args): pass

if __name__=="__main__":
    port=int(os.getenv("PORT","4173")); host=os.getenv("HOST","127.0.0.1"); print(f"SamePage running at http://{host}:{port}"); ThreadingHTTPServer((host,port),Handler).serve_forever()
