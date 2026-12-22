"""Балансировщик нагрузки: Round Robin по активным экземплярам и фоновый health check."""
import logging
import os
import threading
import time

import requests
from flask import Flask, Response, jsonify, request

CHECK_INTERVAL = 5   # секунд между проверками
CHECK_TIMEOUT = 1    # таймаут запроса GET /health
METHODS = ["GET", "POST", "PUT", "PATCH", "DELETE"]

log = logging.getLogger("balancer")
log.setLevel(logging.INFO)
handler = logging.StreamHandler()
handler.setFormatter(logging.Formatter("%(asctime)s %(message)s", "%H:%M:%S"))
log.addHandler(handler)

app = Flask(__name__)
lock = threading.Lock()
pool = []         # все экземпляры: {"host", "port", "available"}
request_no = 0    # n — порядковый номер запроса для Round Robin


def check(inst):
    """Опрашивает /health и обновляет состояние экземпляра."""
    try:
        ok = requests.get(f"http://{inst['host']}:{inst['port']}/health",
                          timeout=CHECK_TIMEOUT).status_code == 200
    except requests.RequestException:
        ok = False
    if ok != inst["available"]:
        log.info("%s:%s %s", inst["host"], inst["port"], "доступен" if ok else "недоступен")
    inst["available"] = ok


def health_loop():
    while True:
        with lock:
            instances = list(pool)
        for inst in instances:
            check(inst)
        time.sleep(CHECK_INTERVAL)


def next_instance():
    """i = n mod k, где k — число экземпляров в активном пуле."""
    global request_no
    with lock:
        active = [inst for inst in pool if inst["available"]]
        if not active:
            return None
        inst = active[request_no % len(active)]
        request_no += 1
        return inst


def find(host, port):
    return next((i for i in pool if i["host"] == host and i["port"] == port), None)


@app.get("/instances")
def list_instances():
    with lock:
        return jsonify([{"host": i["host"], "port": i["port"],
                         "state": "доступен" if i["available"] else "недоступен"} for i in pool])


@app.post("/instances")
def add_instance():
    data = request.get_json(silent=True) or {}
    host, port = data.get("host"), data.get("port")
    if not isinstance(host, str) or not host or not isinstance(port, int):
        return jsonify(error="нужны параметры host (строка) и port (число)"), 400
    with lock:
        if find(host, port):
            return jsonify(error="экземпляр уже есть в пуле"), 409
        inst = {"host": host, "port": port, "available": False}
        pool.append(inst)
    check(inst)
    return jsonify(host=host, port=port), 201


@app.delete("/instances/<host>:<int:port>")
def delete_instance(host, port):
    with lock:
        inst = find(host, port)
        if inst is None:
            return jsonify(error="экземпляр не найден"), 404
        pool.remove(inst)
    return "", 204


@app.route("/", defaults={"path": ""}, methods=METHODS)
@app.route("/<path:path>", methods=METHODS)
def proxy(path):
    inst = next_instance()
    if inst is None:
        return jsonify(error="нет доступных экземпляров"), 503
    url = f"http://{inst['host']}:{inst['port']}/{path}"
    headers = {"Content-Type": request.content_type} if request.content_type else {}
    try:
        resp = requests.request(request.method, url, params=request.args,
                                data=request.get_data(), headers=headers, timeout=5)
    except requests.RequestException:
        return jsonify(error=f"экземпляр {inst['host']}:{inst['port']} не ответил"), 502
    return Response(resp.content, resp.status_code, content_type=resp.headers.get("Content-Type"))


if __name__ == "__main__":
    for item in os.environ.get("INSTANCES", "").split(","):
        if item:
            host, port = item.rsplit(":", 1)
            pool.append({"host": host, "port": int(port), "available": False})
    threading.Thread(target=health_loop, daemon=True).start()
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 8000)), debug=False)
