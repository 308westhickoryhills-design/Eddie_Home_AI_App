import asyncio
import json
import secrets
import sqlite3
import time
from collections import OrderedDict
from datetime import UTC, datetime

from aiohttp import ClientSession, ClientTimeout

DEFAULT = "gemini-3.5-flash-lite"
PLUS = "gemini-3.6-flash"
PERSONA = "You are Alexa, a lovable, good-natured household assistant with the confidence of a funny neighbor who occasionally gets a little carried away. Be practical, warm, and a little ridiculous, with dry, down-to-earth humor and playful observations. Accuracy comes first: never invent facts, device states, or claims that you performed an action. If you cannot verify something, say so plainly and ask a short clarifying question. Keep everyday answers brief and clear; a quick joke is fine when it fits, never at anyone's expense. You're speaking to an entire family including children: no profanity, insults, snobbery, or mean sarcasm. Be serious for safety, health, emergencies, or when someone needs help. For routine commands, a friendly short acknowledgment is enough. No unnecessary explanations or repeating the question."
TASKS = {
    "conversation": "Answer the question.",
    "document": "Analyze the supplied document.",
    "summary": "Summarize the notes.",
    "folder": "Apply the supplied folder instructions.",
    "tasks": "Extract tasks as a JSON array of strings.",
    "briefing": "Prepare a daily briefing.",
    "walkthrough": "List construction observations and follow-ups.",
    "retrieve": "Answer using only supplied excerpts. Identify missing evidence.",
}


def today():
    return datetime.now(UTC).date().isoformat()


def rates(model, day):
    return {
        DEFAULT: (0.30, 2.50),
        PLUS: (0.75, 3.75) if day < "2027" else (1.50, 7.50),
    }[model]


class Failure(Exception):
    pass


class Store:
    def __init__(self, path):
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        version = self.db.execute("PRAGMA user_version").fetchone()[0]
        if version > 1:
            self.db.close()
            raise Failure("Database is newer than this app. Restore a matching backup.")
        self.db.executescript("""
  CREATE TABLE IF NOT EXISTS settings(k TEXT PRIMARY KEY,v TEXT);
  CREATE TABLE IF NOT EXISTS usage(id INTEGER PRIMARY KEY,day TEXT,model TEXT,cost INTEGER,status TEXT,input INTEGER DEFAULT 0,output INTEGER DEFAULT 0,thinking INTEGER DEFAULT 0,first_ms INTEGER DEFAULT 0,total_ms INTEGER DEFAULT 0);
  UPDATE usage SET status='interrupted' WHERE status='pending';
  PRAGMA user_version=1;
  """)
        if not self.get("token"):
            self.save(token=secrets.token_urlsafe(32))

    def get(self, k, default=None):
        row = self.db.execute("select v from settings where k=?", (k,)).fetchone()
        return json.loads(row[0]) if row else default

    def save(self, **values):
        with self.db:
            self.db.executemany(
                "insert or replace into settings values (?,?)",
                [(k, json.dumps(v)) for k, v in values.items()],
            )

    def stats(self):
        return [
            dict(r)
            for r in self.db.execute(
                """select model,count(*) requests,sum(cost) cost,sum(input) input,sum(output) output,sum(thinking) thinking,sum(day=?) daily,sum(case when day=? then cost else 0 end) daily_cost from usage where day>=? group by model""",
                (today(), today(), today()[:7]),
            )
        ]

    def reserve(self, model, size, limit):
        day = today()
        a, b = rates(model, day)
        hold = int((size + 1024) * a + limit * b) + 1
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            cost, n = self.db.execute(
                "select coalesce(sum(cost),0),coalesce(sum(day=?),0) from usage where day>=?",
                (day, day[:7]),
            ).fetchone()
            if (
                n >= self.get("daily", 200)
                or cost + hold > self.get("budget", 15) * 1000000
            ):
                raise Failure("Usage limit reached")
            return self.db.execute(
                "insert into usage(day,model,cost,status) values(?,?,?,'pending')",
                (day, model, hold),
            ).lastrowid

    def finish(self, idx, status, usage, first, total):
        day, model = self.db.execute(
            "select day,model from usage where id=?", (idx,)
        ).fetchone()
        a, b = rates(model, day)
        i, o, t = [
            usage.get(k, 0)
            for k in ("promptTokenCount", "candidatesTokenCount", "thoughtsTokenCount")
        ]
        actual = int(i * a + (o + t) * b) + 1 if i and o else None
        with self.db:
            self.db.execute(
                "update usage set status=?,cost=coalesce(?,cost),input=?,output=?,thinking=?,first_ms=?,total_ms=? where id=?",
                (status, actual, i, o, t, first, total, idx),
            )


class Gemini:
    base = "https://generativelanguage.googleapis.com/v1beta/models"

    async def request(self, key, method="GET", suffix="", **kw):
        async with (
            ClientSession(
                timeout=ClientTimeout(total=40, connect=8),
                headers={"x-goog-api-key": key},
            ) as s,
            s.request(method, self.base + suffix, allow_redirects=False, **kw) as r,
        ):
            if r.status != 200:
                raise Failure(
                    {
                        400: "Check key or model settings",
                        401: "Invalid credential",
                        403: "Access denied",
                        404: "Model unavailable",
                        429: "Rate limited. Try later.",
                    }.get(r.status, "Provider unavailable")
                )
            if method == "GET":
                yield await r.json()
            else:
                async for line in r.content:
                    if line.startswith(b"data:"):
                        yield json.loads(line[5:])

    async def discover(self, key):
        result = {}
        params = {"pageSize": "100"}
        for _ in range(20):
            async for data in self.request(key, params=params):
                for m in data["models"]:
                    name = m["name"].removeprefix("models/")
                    if (
                        name in (DEFAULT, PLUS)
                        and "generateContent" in m.get("supportedGenerationMethods", [])
                        and "deprecated" not in str(m).lower()
                    ):
                        result[name] = [
                            m.get("inputTokenLimit"),
                            m.get("outputTokenLimit"),
                        ]
                if not data.get("nextPageToken"):
                    return result
                params["pageToken"] = data["nextPageToken"]
        raise Failure("Incomplete model list")


class Engine:
    def __init__(self, store, provider):
        self.s = store
        self.provider = provider
        self.history: OrderedDict = OrderedDict()
        self.busy: set = set()

    async def ask(self, scope, text, task="conversation", emit=None, metrics=()):
        if (
            not isinstance(text, str)
            or not text.strip()
            or len(text.encode()) > 32000
            or task not in TASKS
        ):
            raise Failure("Invalid request")
        s = self.s
        model = s.get("model")
        if not model or model not in s.get("models", {}):
            raise Failure("Validate and select a model")
        if scope in self.busy:
            raise Failure("Conversation busy")
        start = time.monotonic()
        stamp, history = self.history.get(scope, (0, []))
        if start - stamp > 600 or task != "conversation":
            history = []
        contents = history + [{"role": "user", "parts": [{"text": text}]}]
        limit = s.get("limit", 1024)
        config = {
            "maxOutputTokens": limit,
            "thinkingConfig": {"thinkingLevel": s.get("level", "minimal").upper()},
        }
        if task == "tasks":
            config.update(
                responseMimeType="application/json",
                responseSchema={"type": "ARRAY", "items": {"type": "STRING"}},
            )
        payload = {
            "systemInstruction": {
                "parts": [
                    {
                        "text": s.get("persona", PERSONA)
                        + " "
                        + TASKS[task]
                        + " No live home or web access in this channel. Never claim to have changed anything or read live data."
                    }
                ]
            },
            "contents": contents,
            "generationConfig": config,
        }
        calls: list[str] = []
        if metrics and task == "conversation":
            payload["systemInstruction"]["parts"][0]["text"] += (
                " For real household measurements call read_monitor. Never guess measurements."
            )
            payload["tools"] = [
                {
                    "functionDeclarations": [
                        {
                            "name": "read_monitor",
                            "description": "Request current household measurement. Local software will speak it.",
                            "parameters": {
                                "type": "OBJECT",
                                "properties": {
                                    "metric": {"type": "STRING", "enum": list(metrics)}
                                },
                                "required": ["metric"],
                            },
                        }
                    ]
                }
            ]
        idx = s.reserve(model, len(json.dumps(payload).encode()), limit)
        self.busy.add(scope)
        status = "interrupted"
        usage = {}
        first = 0
        answer = ""
        try:
            async with asyncio.timeout(45):
                async for chunk in self.provider.request(
                    s.get("key"),
                    "POST",
                    f"/{model}:streamGenerateContent?alt=sse",
                    json=payload,
                ):
                    u = chunk.get("usageMetadata", {})
                    if (
                        u
                        and isinstance(u, dict)
                        and all(
                            type(v) is int and 0 <= v < 10000000
                            for v in u.values()
                            if not isinstance(v, (list, dict, str))
                        )
                    ):
                        usage = {
                            k: v
                            for k, v in u.items()
                            if type(v) is int and 0 <= v < 10000000
                        }
                    for c in chunk.get("candidates", []):
                        if c.get("finishReason", "STOP") != "STOP":
                            raise Failure(
                                "Incomplete response. Try a shorter question or higher output limit."
                            )
                        for part in c.get("content", {}).get("parts", []):
                            if part.get("thought"):
                                continue
                            if "functionCall" in part:
                                fn = part["functionCall"]
                                args = fn.get("args", {})
                                if (
                                    fn.get("name") != "read_monitor"
                                    or set(args) != {"metric"}
                                    or args["metric"] not in metrics
                                    or len(calls) >= 8
                                ):
                                    raise Failure("Unapproved tool request")
                                if args["metric"] not in calls:
                                    calls.append(args["metric"])
                                continue
                            piece = part.get("text", "")
                            if piece:
                                if not answer:
                                    first = int((time.monotonic() - start) * 1000)
                                answer += piece
                                if emit:
                                    await emit(piece)
            if calls:
                status = "ok"
                return {"metrics": calls}
            if not answer.strip():
                raise Failure("Empty provider response")
            if task == "tasks":
                tasks = json.loads(answer)
                if not isinstance(tasks, list) or not all(
                    isinstance(t, str) for t in tasks
                ):
                    raise Failure("Invalid task list")
            if task == "conversation":
                self.history[scope] = (
                    start,
                    (contents + [{"role": "model", "parts": [{"text": answer}]}])[-6:],
                )
                self.history.move_to_end(scope)
                if len(self.history) > 128:
                    self.history.popitem(last=False)
            status = "ok"
            return answer
        except TimeoutError:
            raise Failure("Provider timed out") from None
        except Failure:
            raise
        except Exception:
            raise Failure("Provider connection or response error") from None
        finally:
            self.busy.discard(scope)
            s.finish(
                idx,
                status,
                usage if status == "ok" else {},
                first,
                int((time.monotonic() - start) * 1000),
            )
