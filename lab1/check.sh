#!/bin/bash

URL="https://depresshub.local"

echo "1. HTTP -> HTTPS"
curl -sI http://depresshub.local | grep -Ei 'HTTP/|Location'

echo "2. Балансировка нагрузки"
for i in {1..6}; do
    curl -skI "$URL/api/projects" | grep -i X-Backend
    sleep 0.3
done

echo "3. Проверка alias"
curl -sk "$URL/docs/"
echo

echo "4. Виртуальные хосты"
curl -sk https://hope.local/
echo
curl -skI https://127.0.0.1/ | head -n 1

echo "5. Защита админки"
curl -skI "$URL/admin/" | head -n 1

echo "6. Кастомная ошибка 404"
curl -sk -w "\nHTTP %{http_code}\n" "$URL/abracadabra"

echo "7. Ограничение запросов"
sleep 2
for i in {1..20}; do
    curl -sk -o /dev/null -w "%{http_code} " "$URL/api/projects"
done

echo
echo "Проверка завершена"
