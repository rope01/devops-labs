# Облачные технологии | ИТМО

[Лаба 0](lab0/README.md) | [Лаба 1](lab1/README.md) | [Лаба 2](lab2/README.md)

Лабораторные работы по курсу DevOps.

## DepressHub

GitHub для проектов, которые не пережили стадию энтузиазма.

**Build. Commit. Give up.**

## Стек технологий

фласк и питончик  
HTML / CSS / JavaScript  
PostgreSQL  

## Как все связано

В первой лабе Nginx делит запросы между двумя копиями приложения. Во второй у бэкенда две сети, а у фронтенда нет прямого пути к базе.

```mermaid
flowchart TB
    subgraph L1["Лаба 1 · Nginx"]
        A["Браузер"] -->|HTTPS| N["Nginx"]
        N -->|/api/| B1["backend-1"]
        N -->|/api/| B2["backend-2"]
        B1 --> P["PostgreSQL"]
        B2 --> P
    end
    subgraph L2["Лаба 2 · Docker Compose"]
        C["Браузер"] -->|localhost:8080| F["frontend · Nginx"]
        F -->|frontend_net| B["backend"]
        B -->|database_net| D["db · PostgreSQL"]
        D --- V[("pgdata")]
    end
```

[Тесты API](tests/test_api.py) · [Автопроверка Nginx](lab1/verify.py) · [Результаты запуска](tests/results.txt) · [Настройка Docker](lab2/README.md#docker-compose)

## Локальный запуск

Для Ubuntu и Debian из корня репозитория установите PostgreSQL и питончик с поддержкой виртуальных окружений.

```bash
sudo apt update
sudo apt install -y postgresql python3 python3-venv python3-pip
```

Установите зависимости приложения в отдельное окружение.

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

Запустить PostgreSQL:

```bash
sudo service postgresql start
sudo -u postgres psql
```

При первом запуске в psql создайте пользователя и базу. Задайте пароль по запросу команды `\password`.

```sql
CREATE USER excuses_user;
\password excuses_user
CREATE DATABASE excuses_db OWNER excuses_user;
\q
```

Запустить приложение:

```bash
read -rsp "Пароль пользователя excuses_user: " DB_PASSWORD
echo
export DB_PASSWORD
python app.py
```

Открыть http://localhost:5000

## Как прогнать проверки

Из корня проекта в активном окружении с запущенной PostgreSQL и заданной переменной `DB_PASSWORD` выполните

```bash
python -m unittest discover -s tests -v
```

Для проверки первой лабы понадобятся Nginx и OpenSSL. Если их еще нет, установите пакеты командой `sudo apt install nginx openssl`. Саму проверку запускайте без sudo.

```bash
python lab1/verify.py
```

Скрипт поднимает временный стенд на свободных локальных портах. Он использует базу из настроек приложения и создает таблицу `projects`, если ее еще нет. Существующие записи не меняет. Через пару десятков секунд он завершает свои процессы и удаляет временные файлы. При ошибке возвращает ненулевой код.
