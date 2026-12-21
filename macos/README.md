# OpenStation macOS — первый прототип

Нативное SwiftUI-приложение для пассивного обнаружения USB ID `1B8E:C003` через IOKit, пассивного поиска кандидатов Station Max по BLE и локальной проверки папки ROM и официального OTA-архива `5000000921.zip`. Пассивная проверка USB только перечисляет записи IORegistry, а поиск BLE только читает рекламные пакеты производителя 2309 с типом устройства 2. По отдельному нажатию доступен запрос Amlogic Identity: он использует только USB control IN `0xC0/0x20` через libusb, не меняет конфигурацию USB и не отправляет U-Boot команды. Наличие USB ID или BLE-кандидата не подтверждает модель, ревизию, версию ОС или возможность прошивки.

## Сборка

Для сборки требуются macOS ARM64, Swift из Xcode Command Line Tools, Python 3, PyInstaller 6.22.3 и `libusb` из Homebrew. Python и `libusb` копируются в `.app`; на машине запуска они не нужны. Из корня форка:

```sh
python3 -m venv macos/.venv
macos/.venv/bin/pip install -r macos/requirements-build.txt
zsh macos/build.sh
open macos/build/OpenStationMacOS.app
zsh macos/package_dmg.sh
```

Журнал изменений состояния USB хранится в `~/Library/Application Support/OpenStationMacOS/discovery.log`; серийные номера в него не пишутся. Этот прототип не имеет команд прошивки, сброса или ADB. Локальная `.app` и `.dmg` сборки не подписаны Developer ID и не нотарифицированы. Для подготовки распространяемой сборки предстоят отдельные этапы по [ROADMAP.md](../ROADMAP.md).

Кнопка «Выбрать папку ROM» запускает автономный ARM64 Python-процесс с ограниченным JSON-интерфейсом. Он вызывает существующие функции `verify_rom` и `verify_base_compatibility`, а также требует точного совпадения версии, размеров и SHA-256 с закреплёнными значениями движка. Данные не отправляются в сеть. Совпадение ROM не подтверждает совместимость с конкретной колонкой. Протокол моста: `macos/build/OpenStationMacOS.app/Contents/Resources/Engine/OpenStationEngine capabilities`, `inspect-rom --rom-dir ПАПКА`, `probe-usb`.

Тесты моста: `python3 -B -m unittest discover -s macos/engine -p 'test_*.py' -v`. PyInstaller собирается в режиме `onedir`: режим `onefile` требует системных семафоров при распаковке и не запустился в текущей песочнице сборки. На данном этапе чтение Identity проверено на имитации USB; реальная Станция не подключалась. При отсутствии устройства CLI возвращает «найдено: 0».

Проверка OTA использует размер `883745882` байт и SHA-256 `8bb2df2f34ab09b81017b56c511e4fd32178cd30248f92a1c2fc0f389ae13eee` из `OtaRepository` официального Android-установщика 2.0.10. Файл читается локально, в сеть и на колонку не отправляется. Дальнейший перенос схемы Android-установщика (BLE-настройка, локальная сеть, DNS/OTA-сервер и ADB) ещё не выполнен.

`engine/ota_loopback.py` — отдельный тестовый сервер только на `127.0.0.1`. Он проверяет архив перед запуском, отвечает на запрос обновления и HTTP Range; без архива возвращает «обновления нет». Это прототип протокола для автономных тестов, он не имеет TLS, DNS и доступа из сети станции. Запуск тестов требует разрешения на локальные сокеты: `python3 -B -m unittest discover -s macos/engine -p 'test_*.py' -v`.
