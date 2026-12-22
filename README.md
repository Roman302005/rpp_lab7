# rpp_lab7 — масштабирование сервиса

Flask-сервис (3 экземпляра), балансировщик Round Robin с health check,
PostgreSQL 16, периодическая задача под pg_try_advisory_xact_lock.

Запуск в Docker (наружу опубликован только порт 8000 балансировщика):

```
docker compose build
docker compose up -d
irm http://localhost:8000/instances
```

Остановка с удалением данных: `docker compose down -v`
