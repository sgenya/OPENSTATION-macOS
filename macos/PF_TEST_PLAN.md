# Пробный DNS-маршрут для macOS Internet Sharing

Статус: **подготовлено, не выполнялось**. Проверка только на втором Mac, без станции. PF меняет маршрутизацию DNS и требует прав администратора. Не вводить пароль администратора в чат, журнал или Git.

## Что уже подтверждено

- `mac1` выдаёт второму Mac шлюз и DNS `192.168.2.1` на `bridge100`; обычный запрос Quasar возвращает публичный адрес.
- DNS-прокси на порту 5355 вручную отвечает адресом Mac для Quasar и передаёт `example.com` обычному DNS. UDP/TCP проверены локально; LAN-запросы проверены со второго Mac в домашней сети.
- `pfctl -n` принимает пример правила. Активные системные PF-правила ещё не прочитаны при включённой `mac1`.

## Подготовка к тесту

1. Подключить iPhone USB, включить `mac1`, проверить интернет второго Mac.
2. На втором Mac прочитать текущие IPv4, шлюз и DNS: `ipconfig getpacket en0 | grep -E 'yiaddr|router|domain_name_server|server_identifier'`.
3. На основном Mac прочитать адрес `bridge100`, адрес DNS iPhone USB и активные PF anchors. Для PF нужен `sudo`; пароль вводится только в локальном Терминале Mac.
4. Сгенерировать правило из **свежих** адресов: `python3 -B macos/engine/pf_dns_plan.py --client <IPv4 второго Mac> --gateway <IPv4 bridge100> > /private/tmp/openstation-dns-review.pf`.
5. Проверить файл глазами и разобрать без загрузки: `pfctl -na com.apple/openstation-dns -f /private/tmp/openstation-dns-review.pf`.
6. Запустить DNS-прокси на адресе `bridge100`, порту 5355, с `--client` второго Mac и с действующим upstream DNS за пределами `bridge100`. Вручную проверить оба имени через `dig @<bridge100> -p 5355` со второго Mac.

## Изолированный PF-тест

Применение правила пока **не выполнялось**. После проверки активных anchors правило можно загрузить **только** в отдельный `com.apple/openstation-dns` через `sudo pfctl -a com.apple/openstation-dns -f /private/tmp/openstation-dns-review.pf`. Не использовать `pfctl -f` без `-a`, `pfctl -d` или глобальный `-F`: это затронет правила macOS Internet Sharing.

После загрузки на втором Mac должны работать обычные запросы `dig quasar.yandex.net A +short` (локальный адрес), `dig example.com A +short` (публичный адрес) и открытие обычного сайта. Проверить UDP и TCP. Если любой пункт не проходит, сразу удалить **только** наш anchor: `sudo pfctl -a com.apple/openstation-dns -F all`. Повторить `dig quasar.yandex.net A +short`: ожидается публичный адрес. После теста остановить прокси и выключить `mac1`.

Даже успешный PF-тест не докажет TLS-доверие станции, совместимость `YNDX-00053` или возможность OTA. [Руководство PF для macOS](https://man.freebsd.org/cgi/man.cgi?manpath=macOS+26.7&query=pf.conf&sektion=5) описывает обработку `rdr` и изоляцию loopback; поэтому пробный прокси слушает адрес `bridge100`, а правило ограничено одним клиентом.
