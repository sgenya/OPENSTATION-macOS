# OpenStation macOS — первый прототип

Нативное SwiftUI-приложение для пассивного обнаружения USB ID `1B8E:C003` через IOKit и локальной проверки папки ROM. Пассивная проверка только перечисляет записи IORegistry. По отдельному нажатию доступен запрос Amlogic Identity: он использует только USB control IN `0xC0/0x20` через libusb, не меняет конфигурацию USB и не отправляет U-Boot команды. Наличие USB ID и ответ Identity не подтверждают модель, ревизию, версию ОС или возможность прошивки.

## Сборка

Для сборки требуются macOS ARM64, Swift из Xcode Command Line Tools, Python 3 из Command Line Tools и `libusb` из Homebrew. `libusb` копируется в `.app`, Homebrew на машине запуска не нужен. Из корня форка:

```sh
zsh macos/build.sh
open macos/build/OpenStationMacOS.app
zsh macos/package_dmg.sh
```

Журнал изменений состояния USB хранится в `~/Library/Application Support/OpenStationMacOS/discovery.log`; серийные номера в него не пишутся. Этот прототип не имеет команд прошивки, сброса или ADB. Локальная `.app` и `.dmg` сборки не подписаны Developer ID и не нотарифицированы. Для подготовки распространяемой сборки предстоят отдельные этапы по [ROADMAP.md](../ROADMAP.md).

Кнопка «Выбрать папку ROM» запускает отдельный Python-процесс с ограниченным набором операций. Он вызывает существующие функции `verify_rom` и `verify_base_compatibility`, а также требует точного совпадения версии, размеров и SHA-256 с закреплёнными значениями движка. Данные не отправляются в сеть. Совпадение ROM не подтверждает совместимость с конкретной колонкой. Протокол моста: `python3 -I macos/engine/bridge.py capabilities` или `inspect-rom --rom-dir ПАПКА`.

Тесты моста: `python3 -B -m unittest discover -s macos/engine -p 'test_*.py' -v`. Для автономного распространения потребуется упаковать ARM64 Python runtime; текущая сборка разработки использует `/usr/bin/python3`. На данном этапе чтение Identity проверено на имитации USB; реальная Станция не подключалась. При отсутствии устройства CLI возвращает «найдено: 0».
