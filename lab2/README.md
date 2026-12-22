# Лаба 2. DepressHub в контейнерах

Чтобы перенести DepressHub на другой компьютер, надо вспомнить, как я ставил питончик, библиотеки и PostgreSQL. Проще упаковать все в Docker, пока я еще помню, как это работает.

Установил Docker и Compose в Ubuntu, запустил тестовый контейнер.

```bash
docker --version
docker compose version
sudo docker run hello-world
```

![Docker и Compose установлены](images/docker.png)

[![Works on my machine](images/meme-machine.jpg)](https://xtldr.com/docker/)

## Как делать не надо

Взял `python:3.14`, скопировал весь проект и только потом установил зависимости.

```dockerfile
FROM python:3.14

WORKDIR /app
COPY . .
RUN pip install -r requirements.txt

EXPOSE 5000
CMD ["python", "app.py"]
```

Первая сборка заняла **81,2 секунды**. Образ работает, но внутри остался кеш pip, приложение запускается от `root`, а из-за порядка `COPY` и `RUN` даже правка одной строки заставляет ставить библиотеки заново. Версия патча тоже не зафиксирована.

![Первая сборка плохого образа](images/bad-build.png)

## Как сделать получше

Собираю образ в два этапа. На первом ставлю зависимости, на втором переношу готовое окружение в `slim`. Теперь питончик версии `3.14.11`, приложение запускает `appuser`, а `HEALTHCHECK` проверяет API вместе с базой.

<details>
<summary>Dockerfile.good целиком</summary>

```dockerfile
FROM python:3.14.11-slim AS builder

WORKDIR /app
COPY requirements.txt .
RUN python -m venv /opt/venv
RUN /opt/venv/bin/pip install --no-cache-dir -r requirements.txt

FROM python:3.14.11-slim

COPY --from=builder /opt/venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

RUN useradd -m appuser
WORKDIR /app
COPY app.py .

USER appuser
EXPOSE 5000

HEALTHCHECK --interval=10s --timeout=5s \
CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:5000/api/projects')"

CMD ["python", "app.py"]
```

</details>

После первой сборки добавил `.dockerignore`. Теперь оба Dockerfile обходятся без локального окружения, кеша, Git и `.env`.

```
__pycache__
*.pyc
venv
.git
.env
```

### Сравнение размеров и прав

```bash
sudo docker images depresshub
sudo docker run --rm depresshub:bad whoami
sudo docker run --rm depresshub:good whoami
```

| Проверка | Плохой | Хороший |
|---|---:|---:|
| Место на диске | 1,69 ГБ | 258 МБ |
| Content size | 437 МБ | 63,4 МБ |
| Пользователь | root | appuser |

![Размеры и пользователи](images/sizes.png)

Почти два гигабайта на четыре полумертвых проекта. После переделки образ занимает в 6,6 раза меньше места.

[![Lightweight Docker](images/meme-heavy.jpg)](https://programmerhumor.io/cloud-memes/you-should-use-docker-its-so-light-weight/)

## Проверяю кеш

Прогрел кеш обеих сборок и поменял одну строку в `app.py`. Явно указал стандартную папку `static`.

```python
app = Flask(__name__, static_folder="static")
```

Засек время повторной сборки обоих образов.

```bash
time sudo docker build -t depresshub:bad -f lab2/backend/Dockerfile.bad lab2/backend
time sudo docker build -t depresshub:good -f lab2/backend/Dockerfile.good lab2/backend
```

![Плохой образ, real 27.215s](images/time-bad.png)

![Хороший образ, real 0.849s](images/time-good.png)

| Плохой | Хороший |
|---:|---:|
| 27,215 с | 0,849 с |

В этом замере пересборка ускорилась **в 32 раза**. В первом варианте правка `app.py` сбросила кеш слоя `COPY . .` и всех следующих слоев. Во втором `app.py` попадает в образ уже после установки библиотек из `requirements.txt`. Файл остался прежним, поэтому напротив установки библиотек видно `CACHED`.

## Три контейнера

Nginx отдает `index.html` и отправляет запросы `/api/` на бэкенд. Там их принимает фласк и обращается к PostgreSQL. Порт базы на хост не публикую.

<details>
<summary>Файлы фронтенда · nginx.conf и Dockerfile</summary>

```nginx
server {
    listen 80;
    root /usr/share/nginx/html;
    index index.html;

    location / {
        try_files $uri $uri/ =404;
    }

    location /api/ {
        proxy_pass http://backend:5000;
    }
}
```

```dockerfile
FROM nginx:alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY index.html /usr/share/nginx/html/
```

</details>

## Docker Compose

Сначала запускается PostgreSQL. Когда база готова, стартует бэкенд, а за ним фронтенд. Данные базы храню в томе `pgdata`.

<details>
<summary>compose.yaml целиком</summary>

```yaml
services:
  frontend:
    build: ./frontend
    ports:
      - "127.0.0.1:8080:80"
    depends_on:
      backend:
        condition: service_healthy
    networks:
      - frontend_net

  backend:
    image: depresshub:good
    build:
      context: ./backend
      dockerfile: Dockerfile.good
    environment:
      DB_HOST: db
      DB_NAME: excuses_db
      DB_USER: excuses_user
      DB_PASSWORD: ${DB_PASSWORD}
    depends_on:
      db:
        condition: service_healthy
    networks:
      - frontend_net
      - database_net

  db:
    image: postgres:16-alpine
    environment:
      POSTGRES_DB: excuses_db
      POSTGRES_USER: excuses_user
      POSTGRES_PASSWORD: ${DB_PASSWORD}
    volumes:
      - pgdata:/var/lib/postgresql/data
    healthcheck:
      test: ["CMD", "pg_isready", "-U", "excuses_user", "-d", "excuses_db"]
      interval: 5s
      timeout: 3s
      retries: 10
    networks:
      - database_net

networks:
  frontend_net:
  database_net:
    internal: true

volumes:
  pgdata:
```

</details>

Формат настроек есть в [.env.example](.env.example). При первом запуске команда ниже сама создает `.env` со случайным паролем. Если том `pgdata` уже существует, сохраните прежний пароль.

```bash
cd lab2  # из корня репозитория
[ -e .env ] || (umask 077; printf 'DB_PASSWORD=%s\n' "$(openssl rand -hex 16)" > .env)
sudo docker compose up -d --build
sudo docker compose ps
```

![Все три сервиса работают](images/compose.png)

Сайт открывается на http://localhost:8080.

### Под каким пользователем работает бэкенд

Проверил `whoami` прямо в работающем контейнере.

```bash
sudo docker compose up -d
sudo docker compose ps
sudo docker compose exec backend whoami
```

![Три запущенных сервиса и ответ appuser в контейнере бэкенда](images/compose-user.png)

Все три сервиса запущены. Бэкенд и база прошли проверки готовности. `whoami` вернул `appuser`, как и задано в [Dockerfile.good](backend/Dockerfile.good).

## Переживет ли проект удаление контейнера базы?

Добавил через API проект `docker-final-v8`, удалил контейнер PostgreSQL и создал его заново.

```bash
sudo docker compose stop db
sudo docker rm lab2-db-1
sudo docker compose up -d --wait db
curl -s http://localhost:8080/api/projects | python -m json.tool --no-ensure-ascii
```

![Запись до и после удаления контейнера](images/persistence.png)

Запись с ID 1 осталась в томе `pgdata`. Впервые в жизни заброшенный проект оказался таким живучим.

## Может ли фронтенд добраться до базы?

Сначала попробовал подключиться к `db:5432` по имени из обоих контейнеров.

```bash
sudo docker compose exec -T frontend sh -c 'nc -w 3 db 5432 </dev/null; echo "Exit code: $?"'

sudo docker compose exec -T backend python -c 'import socket; socket.create_connection(("db", 5432), 3).close(); print("Connection successful")'

curl -sI http://localhost:8080/api/projects
```

![Результат проверки доступа](images/network.png)

Бэкенд подключился, API через Nginx вернул `200 OK`. На фронтенде получил `nc: bad address 'db'` и код 1.

### А если знать IP?

Пока ясно только, что фронтенд не нашел `db` по имени. Взял IP базы через `docker inspect` и повторил проверку без DNS.

```bash
DB_IP=$(sudo docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' lab2-db-1)
echo "Database IP: $DB_IP"

echo "=== Backend -> Database ==="
sudo docker compose exec -T backend python -c "import socket; socket.create_connection(('$DB_IP', 5432), 3).close(); print('Connection successful')"

echo "=== Frontend -> Database ==="
sudo docker compose exec -T frontend nc -w 3 "$DB_IP" 5432 </dev/null
echo "Exit code: $?"
```

![Подключение к PostgreSQL по IP. Бэкенд подключился, проверка с фронтенда вернула код 1](images/network-ip.webp)

Оба контейнера обращались к `172.19.0.2:5432`. Бэкенд вывел `Connection successful`, а на фронтенде `nc` вернул код 1.

В [compose.yaml](compose.yaml) у фронтенда и базы нет общей сети. Только бэкенд подключен и к `frontend_net`, и к `database_net`.

## Что в итоге

В нулевой лабе я создал сайт для заброшенных проектов. Во второй сделал так, чтобы его было удобно забрасывать на любом компьютере с Docker.
