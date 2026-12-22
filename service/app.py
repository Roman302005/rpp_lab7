"""Экземпляр сервиса: health check, счётчик посещений и периодическая задача."""
import logging
import os
import threading
import time

import psycopg
from flask import Flask, jsonify

INSTANCE_ID = os.environ["INSTANCE_ID"]
PORT = int(os.environ["PORT"])
DATABASE_URL = os.environ.get("DATABASE_URL", "postgresql://rpp:rpp@localhost:5432/rpp_lab7")

JOB_LOCK_KEY = 7001   # ключ рекомендательной блокировки, общий для всех экземпляров
JOB_INTERVAL = 10     # период фоновой задачи, секунд

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s", datefmt="%H:%M:%S")
logging.getLogger("werkzeug").setLevel(logging.WARNING)  # не выводить каждый запрос /health
log = logging.getLogger(INSTANCE_ID)

app = Flask(__name__)


@app.get("/health")
def health():
    return jsonify(status="ok", instance=INSTANCE_ID)


@app.get("/process")
def process():
    return jsonify(instance=INSTANCE_ID)


@app.post("/visits")
def add_visit():
    # счётчик хранится в PostgreSQL, увеличение — один атомарный UPDATE
    with psycopg.connect(DATABASE_URL) as conn:
        value = conn.execute(
            "UPDATE counters SET value = value + 1 WHERE name = 'visits' RETURNING value"
        ).fetchone()[0]
    return jsonify(value=value, instance=INSTANCE_ID)


@app.get("/visits")
def get_visits():
    with psycopg.connect(DATABASE_URL) as conn:
        value = conn.execute("SELECT value FROM counters WHERE name = 'visits'").fetchone()[0]
    return jsonify(value=value, instance=INSTANCE_ID)


def run_job():
    """Один запуск периодической задачи; всё выполняется в одной транзакции."""
    slot = int(time.time()) // JOB_INTERVAL * JOB_INTERVAL  # начало текущего интервала
    with psycopg.connect(DATABASE_URL) as conn:
        if not conn.execute("SELECT pg_try_advisory_xact_lock(%s)", (JOB_LOCK_KEY,)).fetchone()[0]:
            log.info("пропуск: блокировка занята другим экземпляром")
            return
        if conn.execute("SELECT 1 FROM job_runs WHERE slot = to_timestamp(%s)", (slot,)).fetchone():
            log.info("пропуск: задача в этом интервале уже выполнена")
            return
        # задача: снимок счётчика посещений
        value = conn.execute("SELECT value FROM counters WHERE name = 'visits'").fetchone()[0]
        conn.execute(
            "INSERT INTO job_runs (slot, instance_id, started_at) VALUES (to_timestamp(%s), %s, now())",
            (slot, INSTANCE_ID),
        )
        log.info("задача выполнена: visits = %s", value)
    # выход из блока with — COMMIT, блокировка снимается автоматически


def job_loop():
    while True:
        time.sleep(JOB_INTERVAL - time.time() % JOB_INTERVAL)  # до начала следующего интервала
        try:
            run_job()
        except psycopg.Error as exc:
            log.warning("ошибка задачи: %s", exc)


if __name__ == "__main__":
    threading.Thread(target=job_loop, daemon=True).start()
    app.run(host="0.0.0.0", port=PORT, debug=False)
