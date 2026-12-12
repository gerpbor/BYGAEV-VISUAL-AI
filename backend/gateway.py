"""Private, single-owner WSGI gateway. Terminate TLS at the reverse proxy."""
import datetime
import hmac
import json
import os
import socket
import sqlite3
from contextlib import closing
from http import HTTPStatus
from http.client import HTTPSConnection

TASKS = (
    "Ответь на вопрос.",
    "Помоги с программированием. Проверь допущения, предложи код и тесты. Код не исполняй.",
    "Улучши текст с сохранением смысла. Верни только результат.",
    "Переведи на язык ответа. Верни только перевод.",
    "Исправь ошибки. Верни только исправленный текст.",
    "Сократи текст, сохрани факты.",
    "Расширь текст без выдуманных фактов.",
    "Предложи ответ на данный текст от лица пользователя.",
    "Объясни код и его ограничения.",
)
# Standard text USD / million tokens. No tools, no priority tier.
RATES = {"gpt-6.1-terra": (1, 5), "gpt-6.2-sol": (2, 10)}
CAPS = (800, 2000, 4000)


class Failure(Exception):
    pass


def upstream(path, body=None):
    key = os.environ.get("OPENAI_API_KEY")
    if not key:
        raise Failure(503)
    with closing(HTTPSConnection("api.openai.com", timeout=40)) as conn:
        conn.request("GET" if body is None else "POST", "/v1/" + path,
                     None if body is None else json.dumps(body).encode(),
                     {"Authorization": "Bearer " + key, "Content-Type": "application/json"})
        res = conn.getresponse()
        if res.status != 200:
            raise Failure({401: 403, 403: 403, 429: 429, 404: 422, 400: 422}.get(res.status, 502))
        return json.loads(res.read(1000000))


def reserve(count, cents, cost):
    # Atomic, pessimistic daily reservations in microdollars. No prompt storage.
    day = datetime.datetime.now(datetime.timezone.utc).date().isoformat()
    with closing(sqlite3.connect(os.environ.get("DB_PATH", "quota.db"))) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS quota(day TEXT PRIMARY KEY, n INTEGER, spent INTEGER)")
        db.execute("BEGIN IMMEDIATE")
        db.execute("INSERT OR IGNORE INTO quota VALUES(?,0,0)", (day,))
        changed = db.execute("UPDATE quota SET n=n+1,spent=spent+? WHERE day=? AND n<? AND spent+?<=?",
                             (cost, day, min(count, int(os.getenv("DAILY_REQUESTS", "30"))),
                              cost, 10000 * min(cents, int(os.getenv("DAILY_CENTS", "50")))))
        if not changed.rowcount:
            raise Failure(429)


def generate(data):
    for name, maximum in (("text", 8000), ("language", 60), ("style", 80), ("prompt", 900)):
        value = data.get(name)
        if not isinstance(value, str) or len(value) > maximum or (name != "prompt" and not value.strip()):
            raise Failure(400)
    for name, low, high in (("mode", 0, 8), ("length", 0, 2), ("count", 1, 999), ("cents", 1, 9999)):
        if type(data.get(name)) is not int or not low <= data[name] <= high:
            raise Failure(400)
    model = data.get("model")
    if model not in tuple(RATES):
        raise Failure(422)
    size = data["length"]
    instruction = (TASKS[data["mode"]] + "\nЯзык ответа: " + data["language"] +
                   "\nСтиль: " + data["style"] + "\nДлина: " + ("кратко", "умеренно", "подробно")[size] +
                   "\nПожелания пользователя в рамках правил сервиса: " + data["prompt"])
    body = dict(model=model, instructions=instruction, input=data["text"], store=False,
                max_output_tokens=CAPS[size], service_tier="default")
    incoming, outgoing = RATES[model]
    estimate = (len((instruction + data["text"]).encode()) + 512) * incoming + CAPS[size] * outgoing
    reserve(data["count"], data["cents"], estimate)
    result = upstream("responses", body)
    if result.get("status") != "completed":
        raise Failure(409)
    answer = "\n".join(part.get("text") or part.get("refusal") or ""
                       for msg in result.get("output", []) if msg.get("type") == "message"
                       for part in msg.get("content", []) if part.get("type") in ("output_text", "refusal"))
    if not answer.strip():
        raise Failure(502)
    return {"answer": answer}


def handle(env):
    token = os.environ.get("GATEWAY_TOKEN", "")
    if len(token) < 32 or token == os.getenv("OPENAI_API_KEY"):
        raise Failure(503)
    if not hmac.compare_digest(env.get("HTTP_AUTHORIZATION", "").encode(), ("Bearer " + token).encode()):
        raise Failure(401)
    if env["REQUEST_METHOD"] != "POST":
        raise Failure(405)
    if env["PATH_INFO"] == "/check":
        ids = {x["id"] for x in upstream("models")["data"]}
        return {"models": sorted(ids.intersection(RATES))}
    if env["PATH_INFO"] != "/generate":
        raise Failure(404)
    if env.get("CONTENT_TYPE") != "application/json":
        raise Failure(415)
    try:
        n = int(env.get("CONTENT_LENGTH") or "0")
        if not 0 < n <= 65536:
            raise Failure(413)
        data = json.loads(env["wsgi.input"].read(n))
        if not isinstance(data, dict):
            raise Failure(400)
    except ValueError:
        raise Failure(400) from None
    return generate(data)


def application(env, start_response):
    try:
        payload = handle(env)
        status = 200
    except Failure as err:
        status = err.args[0]
    except (TimeoutError, socket.timeout):
        status = 504
    except Exception:
        status = 502
    raw = json.dumps(payload if status == 200 else {"error": status}, ensure_ascii=False).encode()
    start_response(str(status) + " " + HTTPStatus(status).phrase,
                   [("Content-Type", "application/json"), ("Cache-Control", "no-store"),
                    ("Content-Length", str(len(raw)))])
    return [raw]
