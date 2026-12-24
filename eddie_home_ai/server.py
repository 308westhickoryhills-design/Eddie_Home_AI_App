import hashlib
import os
import secrets
import time
from pathlib import Path

from aiohttp import web

from .engine import DEFAULT, PERSONA, TASKS, Engine, Failure, Gemini, Store
from .phrases import ACTIONS, DEFAULT_PHRASES, normalize, valid_custom
from .rooms import safe_status, text_id, validate_profile

CLIENT = web.RequestKey("client", str)
METRICS = (
    "Solar",
    "Home demand",
    "Battery charge",
    "Battery power",
    "Grid",
    "HVAC",
    "Temperature",
    "Humidity",
    "Freezer",
    "Battery runtime",
)
ROOT = Path(__file__).parent
SUPERVISOR = "172.30.32.2"


def require(ok):
    if not ok:
        raise Failure("Check settings or refresh the inventory")


def trusted(request):
    return request.remote == SUPERVISOR


def enrollment(s, sats):
    policy = s.get("policy", {})
    known = set(s.get("known", []))
    for key, item in sats.items():
        if key not in known and s.get("auto", False):
            policy.setdefault(key, "assign")
        known.add(key)
    if known != set(s.get("known", [])):
        s.save(known=sorted(known), policy=policy)
    previous = s.get("previous", {})
    changes = {}
    for key, item in sats.items():
        action = policy.get(key)
        current = item.get("current")
        if (
            not item.get("ready")
            or not current
            or current in ("unknown", "unavailable")
        ):
            continue
        if action == "assign" and current != "Eddie":
            previous.setdefault(key, current)
            changes[key] = "Eddie"
        if action == "restore" and key in previous:
            if current == previous[key]:
                previous.pop(key)
                policy[key] = "off"
            elif current == "Eddie" and previous[key] in item["options"]:
                changes[key] = previous[key]
    if previous != s.get("previous", {}) or policy != s.get("policy", {}):
        s.save(previous=previous, policy=policy)
    return changes


def create(s, provider=None):
    engine = Engine(s, provider or Gemini())
    inventory: dict = {}
    last = 0.0

    @web.middleware
    async def security(request, handler):
        try:
            if request.path == "/health":
                return web.json_response({"ok": True})
            if request.path.startswith("/v1/"):
                token = request.headers.get("Authorization", "").removeprefix("Bearer ")
                if not token or not request.headers.get("Authorization", "").startswith(
                    "Bearer "
                ):
                    raise web.HTTPUnauthorized()
                if secrets.compare_digest(token, s.get("token")):
                    request[CLIENT] = "ha"
                else:
                    account = s.get("clients", {}).get(
                        hashlib.sha256(token.encode()).hexdigest()
                    )
                    if not account:
                        raise web.HTTPUnauthorized()
                    request[CLIENT] = account
            elif not trusted(request) or (
                request.method == "POST" and request.headers.get("X-Eddie") != "1"
            ):
                raise web.HTTPForbidden()
            r = await handler(request)
        except web.HTTPException:
            raise
        except Failure as ex:
            r = web.json_response({"error": str(ex)}, status=400)
        except Exception:
            r = web.json_response(
                {"error": "Could not complete request. Check connection and settings."},
                status=400,
            )
        r.headers.update(
            {
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
                "Content-Security-Policy": "default-src 'self'; style-src 'unsafe-inline'; object-src 'none'; base-uri 'none'; form-action 'none'",
            }
        )
        return r

    app = web.Application(middlewares=[security], client_max_size=4 * 1024 * 1024)

    async def static(r):
        return web.FileResponse(ROOT / ("index.html" if r.path == "/" else "app.js"))

    async def admin(r):
        d = await r.json()
        op = d["op"]
        if op == "pair":
            return web.json_response({"token": s.get("token")})
        if op == "issue":
            token = secrets.token_urlsafe(36)
            clients = s.get("clients", {})
            clients[hashlib.sha256(token.encode()).hexdigest()] = (
                "app-" + secrets.token_hex(12)
            )
            s.save(clients=clients)
            return web.json_response({"token": token})
        if op == "revoke":
            s.save(clients={})
            engine.history.clear()
        if op == "discover":
            key = d.get("key") or s.get("key")
            require(
                key and key.isascii() and key.isprintable() and d.get("paid") is True
            )
            models = await engine.provider.discover(key)
            old = s.get("model")
            s.save(
                key=key,
                models=models,
                model=old if old in models else None,
                checked=int(time.time()),
            )
            engine.history.clear()
        elif op == "save":
            require(
                d["model"] in s.get("models", {})
                and d["level"] in ["minimal", "medium", "high"]
                and 0 < len(d["persona"]) <= 1500
            )
            for k, lo, hi in [
                ("daily", 1, 10000),
                ("budget", 0, 1000),
                ("limit", 128, 8192),
            ]:
                require(type(d[k]) is int and lo <= d[k] <= hi)
            s.save(
                **{
                    k: d[k]
                    for k in ("model", "level", "persona", "limit", "budget", "daily")
                }
            )
            engine.history.clear()
        elif op == "test":
            return web.json_response(
                {"text": await engine.ask(secrets.token_hex(), d["text"])}
            )
        elif op == "permissions":
            access = s.get("access", {})
            for key, mode in d["items"].items():
                if mode == "off":
                    access.pop(key, None)
                    continue
                item = inventory["entities"][key]
                require(
                    item["exposed"]
                    and (mode == "read" or (mode == "control" and item["control"]))
                )
                access[key] = mode
            s.save(access=access)
        elif op == "room_save":
            require(
                last
                and time.monotonic() - last < 70
                and inventory.get("room_support") is True
            )
            area = d.get("area")
            rooms = s.get("rooms", {})
            require(text_id(area) and (area in rooms or len(rooms) < 100))
            rooms[area] = validate_profile(
                area, d.get("profile"), inventory, s.get("access", {})
            )
            s.save(rooms=rooms)
        elif op in ("room_disable", "room_remove", "room_snooze"):
            area = d.get("area")
            rooms = s.get("rooms", {})
            require(text_id(area) and area in rooms)
            if op == "room_remove":
                del rooms[area]
            elif op == "room_disable":
                rooms[area]["enabled"] = False
            else:
                minutes = d.get("minutes")
                require(type(minutes) is int and 0 <= minutes <= 1440)
                rooms[area]["snooze_until"] = (
                    time.time() + minutes * 60 if minutes else 0
                )
            s.save(rooms=rooms)
        elif op == "phrase_add":
            phrase = normalize(d.get("phrase"))
            action = d.get("action")
            phrases = s.get("phrases", DEFAULT_PHRASES).copy()
            if not isinstance(action, str) or not valid_custom(phrase, action):
                raise Failure(
                    "Choose a new exact phrase (at least two words), not an existing command, and a listed action."
                )
            if phrase in phrases:
                raise Failure(
                    "That phrase already exists. Remove it before redefining it."
                )
            require(len(phrases) < 500)
            phrases[phrase] = action
            s.save(phrases=phrases)
        elif op == "phrase_remove":
            phrase = normalize(d.get("phrase"))
            phrases = s.get("phrases", DEFAULT_PHRASES).copy()
            require(phrase in phrases)
            del phrases[phrase]
            s.save(phrases=phrases)
        elif op == "phrase_defaults":
            phrases = s.get("phrases", DEFAULT_PHRASES).copy()
            require(len(phrases.keys() | DEFAULT_PHRASES.keys()) <= 500)
            s.save(phrases={**DEFAULT_PHRASES, **phrases})
        elif op == "voice":
            policy = s.get("policy", {})
            for k, v in d["items"].items():
                require(k in inventory["sats"] and v in ("assign", "restore", "off"))
                policy[k] = v
            if d.get("auto") is True:
                require(last and time.monotonic() - last < 70)
            s.save(policy=policy, auto=d.get("auto", s.get("auto", False)) is True)
        elif op == "pipeline":
            require(d["stt"] in inventory["stt"] and d["tts"] in inventory["tts"])
            s.save(pipeline=[d["stt"], d["tts"]])
        elif op == "monitor":
            for k in d["mapping"].values():
                if k:
                    require(
                        k in inventory["entities"]
                        and s.get("access", {}).get(k) == "read"
                    )
            require(set(d["mapping"]) <= set(METRICS) and 0 <= d["capacity"] <= 10000)
            s.save(mapping=d["mapping"], capacity=d["capacity"])
        elif op == "step":
            require(type(d["value"]) is int and 0 <= d["value"] <= 6)
            s.save(step=d["value"])
        elif op not in ("state", "revoke"):
            raise Failure("Unknown action")
        recent = [
            dict(row)
            for row in s.db.execute("select * from usage order by id desc limit 12")
        ]
        defaults: dict[str, object] = dict(
            model=None,
            models={},
            checked=0,
            persona=PERSONA,
            level="minimal",
            limit=1024,
            budget=15,
            daily=200,
            access={},
            policy={},
            auto=False,
            step=0,
            mapping={},
            capacity=0,
            previous={},
            pipeline=[],
            phrases=DEFAULT_PHRASES,
            rooms={},
        )
        config = {k: s.get(k, v) for k, v in defaults.items()}
        return web.json_response(
            dict(
                config=config,
                inventory=inventory,
                online=bool(last and time.monotonic() - last < 70),
                stats=s.stats(),
                recent=recent,
                default=DEFAULT,
                default_persona=PERSONA,
                phrase_actions=[
                    {"id": key, "label": values[2]} for key, values in ACTIONS.items()
                ],
                version="0.1.2",
            )
        )

    async def api(r):
        nonlocal inventory, last
        client = r[CLIENT]
        op = r.match_info["op"]
        d = await r.json()
        if op in ("sync", "ping", "permissions"):
            if client != "ha":
                raise web.HTTPForbidden()
            changes = {}
            if op == "sync":
                inventory = dict(d)
                inventory["room_status"] = safe_status(
                    d.get("room_status"), s.get("rooms", {})
                )
                last = time.monotonic()
                changes = enrollment(s, d["sats"])
            return web.json_response(
                dict(
                    access=s.get("access", {}),
                    changes=changes,
                    pipeline=s.get("pipeline", []),
                    mapping=s.get("mapping", {}),
                    capacity=s.get("capacity", 0),
                    phrases=s.get("phrases", DEFAULT_PHRASES),
                    rooms=s.get("rooms", {}),
                )
            )
        if op not in TASKS or (client == "ha" and op != "conversation"):
            raise web.HTTPForbidden()
        scope = (
            client,
            str(d.get("origin", ""))[:256] if client == "ha" else "",
            str(d.get("session") or secrets.token_hex())[:128],
        )
        if d.get("end"):
            engine.history.pop(scope, None)
            return web.json_response({"text": "Goodbye."})
        metrics = []
        if client == "ha" and d.get("local") is True:
            access = s.get("access", {})
            metrics = [
                k
                for k, v in s.get("mapping", {}).items()
                if k in METRICS and access.get(v) == "read"
            ]
            if (
                "Battery charge" in metrics
                and "Battery power" in metrics
                and s.get("capacity")
            ):
                metrics.append("Battery runtime")
        result = await engine.ask(scope, d["text"], op, metrics=metrics)
        return web.json_response(
            result if isinstance(result, dict) else {"text": result}
        )

    app.router.add_get("/", static)
    app.router.add_get("/app.js", static)
    app.router.add_post("/admin", admin)
    app.router.add_post("/v1/{op}", api)

    async def close(app):
        s.db.close()

    app.on_cleanup.append(close)
    return app


if __name__ == "__main__":
    os.umask(0o077)
    Path("/data").mkdir(exist_ok=True)
    web.run_app(
        create(Store("/data/eddie.db")),
        port=8099,
        access_log=None,
        handler_cancellation=True,
    )
