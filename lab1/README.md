# Лаба 1. DepressHub пережил падение бэкенда

Проекты на DepressHub можно забрасывать сколько угодно. Сам сайт хотелось бы оставить в живых.

За статику отвечает Nginx. Запросы к `/api/projects` он делит между двумя копиями приложения на фласк. База PostgreSQL у них общая.

[Конфиг сайта](nginx.conf) · [Скрипт проверок](check.sh) · [Вывод в текстовом виде](check_output.txt)

## Первым делом у меня упали оба бэкенда

В Ubuntu установил Nginx, OpenSSL и apache2-utils. Проверил версию Nginx и убедился, что он запущен.

![DepressHub](images/screen-1.png)

По заданию нужно было уронить один бэкенд. Я перевыполнил план еще до настройки Nginx.

Оба процесса завершились с `Exit 1`. В логах нашел `password authentication failed`. Сменил пароль в PostgreSQL и запустил обе копии с новым паролем.

```
source venv/bin/activate
read -rsp "Пароль БД " DB_PASSWORD
echo
export DB_PASSWORD
INSTANCE_ID=backend-1 PORT=5001 python app.py > /tmp/backend1.log 2>&1 &
INSTANCE_ID=backend-2 PORT=5002 python app.py > /tmp/backend2.log 2>&1 &
```

На обоих портах получил `200 OK`. По заголовку `X-Backend` видно, кто ответил.

![DepressHub](images/screen-2.png)

![DepressHub](images/m1.png)

## Два сайта на одном IP

В `/etc/hosts` привязал оба домена к `127.0.0.1`. Через OpenSSL выпустил один самоподписанный сертификат на оба имени. При проверке с `curl -k` доверие к сертификату не проверял.

![DepressHub](images/screen-3.png)

На `depresshub.local` лежат заброшенные проекты. На `hope.local` я решил собрать все завершенные. Для второго сайта база данных пока не понадобилась.

Сайты положил в `/var/www/depresshub` и `/var/www/hope`. Для DepressHub добавил документацию, админку и свою 404. Пользователя `admin` создал через `htpasswd`. Ключ и хеш пароля в Git не попали.

![DepressHub](images/screen-4.png)

![DepressHub](images/m2.png)

## Как Nginx раздает работу

Подключил [nginx.conf](nginx.conf) через `sites-enabled/depresshub` внутри блока `http`. Сертификат и ключ лежат в `/etc/nginx/ssl/`, пароли для админки храню в виде хешей в `/etc/nginx/.htpasswd`.

На каждом адресе и порту нужен только один `default_server`. Проверил конфиг через `sudo nginx -t` и применил его командой `sudo systemctl reload nginx`.

### Два бэкенда на портах 5001 и 5002

<details>
<summary>Как настроены балансировка и лимит запросов</summary>

```
upstream depresshub_backend {
    zone backends 64k;
    server 127.0.0.1:5001 max_fails=1 fail_timeout=10s;
    server 127.0.0.1:5002 max_fails=1 fail_timeout=10s;
}

limit_req_zone $binary_remote_addr zone=api_limit:10m rate=5r/s;
```

```
location /api/ {
    limit_req zone=api_limit burst=5 nodelay;
    limit_req_status 429;
    proxy_pass http://depresshub_backend;
    proxy_set_header Host $host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_next_upstream error timeout http_502 http_503 http_504;
}
```

</details>

Обычно запросы идут по очереди. Если один бэкенд недоступен, Nginx пробует второй и на 10 секунд исключает упавший. Через `zone` рабочие процессы делятся этой информацией.

### Редирект и балансировка

HTTP вернул `301`. Из шести запросов по HTTPS каждый бэкенд получил по три.

![DepressHub](images/screen-5.png)

## Почему при лимите в пять запросов прошли шесть?

Установил лимит в 5 запросов в секунду с одного IP. При пустой очереди `burst=5 nodelay` пропускает первый запрос и еще пять сразу. Остальные 14 получили `429`.

Заодно проверил `alias`. По адресу `/docs/` открылась вся документация проекта. Пока она состоит из одной фразы.

> Начнем писать, когда закончим проект.

![DepressHub](images/screen-6.png)

## Теперь ломаю по плану

Через `jobs -l` и `ss -ltnp` нашел процесс на порту 5002. Остановил его командой `kill 2569`. Для повторения подставьте свой PID.

Оставил только порт 5001 и пять раз обратился к API.

```
for i in {1..5}; do
    curl -skI https://depresshub.local/api/projects | grep -Ei 'HTTP/|X-Backend'
    sleep 0.3
done
```

**Пять запросов, пять ответов `200 OK` от `backend-1`.** Главную страницу Nginx отдал бы и без обоих бэкендов, поэтому я проверял API.

![DepressHub](images/screen-7.png)

### Возвращение второго бэкенда

Вернул вторую копию на порт 5002. На третьем запросе снова увидел `backend-2`, дальше ответы чередовались.

![DepressHub](images/screen-8.png)

![DepressHub](images/m3.png)

## Семь проверок из задания

| Проверка | Что получил | Подтверждение |
|---|---|---|
| HTTP на HTTPS | 301 и Location https://depresshub.local/ | [Заголовки](images/screen-5.png) |
| Балансировка | `backend-2` и `backend-1` по очереди, по три ответа | [Вывод](check_output.txt) |
| Остановка backend-2 | Пять ответов 200 OK от backend-1 | [После остановки](images/screen-7.png) |
| Админка без пароля | 401 Unauthorized | [Запрос](images/screen-6.png) |
| Частые запросы | 6 ответов 200 и 14 ответов 429 | [Серия запросов](images/screen-9.png) |
| Разные имена сайтов | hope.local отдал HopeHub, запрос по IP вернул 404 | [Ответы](images/screen-6.png) |
| Страница, которой нет | HTTP 404 и текст про стартап | [HTML и код](check_output.txt) |

### Как повторить

Запустите оба бэкенда и Nginx. Из корня проекта выполните

```bash
./lab1/check.sh
```

Скрипт проверяет в том числе `alias`. Сравните ответы с [моим запуском](check_output.txt). Отказ проверяется отдельно. Остановите процесс на порту 5002, повторите [пять запросов](#теперь-ломаю-по-плану) и верните процесс.

![DepressHub](images/screen-9.png)

### Как уронить бэкенд одной командой

```bash
python lab1/verify.py
```

[Скрипт](verify.py) берет правила из `nginx.conf`, подставляет временные пути и порты, готовит тестовые страницы, сертификат и пароль. Системные настройки Nginx и `/etc/hosts` остаются как были.

На отдельном стенде он проверяет редирект, оба сайта, `alias`, свою 404 и два входа в админку. Без пароля ждет `401`, с паролем `200`. Затем проверяет чередование ответов, останавливает второй бэкенд и пять раз запрашивает API. После перезапуска ждет, пока истечет `fail_timeout`, и проверяет, что отвечают оба. В конце отправляет 24 запроса, чтобы поймать `429`.

[Подготовка](../README.md#как-прогнать-проверки) · [Вывод автопроверки](../tests/results.txt)

## Что в итоге

Две копии приложения с одним неверным паролем оказались ровно настолько же полезны, как одна.

База и Nginx пока в единственном экземпляре. А вот один бэкенд теперь официально можно забросить.

P. S. Все мемы придумал мой мозг, а нарисовал ChatGPT. Так что за то, насколько смешно получилось, я ответственности не несу. Ну ладно, половину несу.
