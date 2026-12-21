# OpenStation macOS — первый прототип

Нативное SwiftUI-приложение для пассивного обнаружения USB ID `1B8E:C003` через IOKit. Оно только перечисляет записи IORegistry, не открывает интерфейс USB и не отправляет команд устройству. Наличие этого ID не подтверждает модель, ревизию, версию ОС или возможность прошивки.

## Сборка

Требуются macOS ARM64 и Swift из Xcode Command Line Tools. Из корня форка:

```sh
zsh macos/build.sh
open macos/build/OpenStationMacOS.app
zsh macos/package_dmg.sh
```

Журнал изменений состояния USB хранится в `~/Library/Application Support/OpenStationMacOS/discovery.log`; серийные номера в него не пишутся. Этот прототип не имеет команд прошивки, сброса или ADB. Локальная `.app` и `.dmg` сборки не подписаны Developer ID и не нотарифицированы. Для интеграции с Python-движком и подготовки распространяемой сборки предстоят отдельные этапы по [ROADMAP.md](../ROADMAP.md).
