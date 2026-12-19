# CODESYS PLCopen MCP

**Проверяйте изменения в проектах CODESYS до подключения к контроллеру.**

Сравните два экспорта CODESYS 3.5 в формате PLCopen XML из терминала или MCP-клиента. Сервер показывает изменения в типах, переменных и блоках программы (POU). Изменения тела POU видны по отпечатку, без передачи исходного кода ST в ответе.

`локальный stdio` · `только чтение` · `стандартная библиотека Python` · [Условия публикации](NOTICE.md#publication-terms)

```mermaid
flowchart LR
    A["CODESYS 3.5"] -->|"Ручной экспорт PLCopen XML"| B["Выбранные XML-файлы"]
    B -->|"Загрузка при запуске"| C["Локальный индекс деклараций"]
    C -->|"stdio"| D["MCP-клиент"]
    C -->|"Команда → JSON"| E["Терминал"]
```

## Быстрый старт

Из корня репозитория выполните команду. Нужен обновлённый CPython для macOS или Linux. Сторонние пакеты не нужны, примеры не содержат реальных проектов.

```sh
python3 -IB codesys_mcp.py --root examples --share A=v1.xml --share B=v2.xml \
  --call codesys_diff --arguments '{"before":"A","after":"B"}'
```

Ожидаются четыре изменённые строки: тип `Meter`, его поле `Samples`, функциональный блок `Sample` и его выход `Value`. Например, `Samples` меняется с `ARRAY[0..3] OF INT` на `ARRAY[0..7] OF DINT`. Изменение поля может отразиться и в строке всего типа: это не две отдельные ошибки.

## Подключение к MCP-клиенту

Клиент запускает сервер с `--serve` вместо `--call`. Используйте отдельную папку для экспортов и перечислите только те файлы, которые разрешено открыть клиенту.

```sh
PY="$(command -v python3)"
codex mcp add codesys-plcopen -- "$PY" -IB "$PWD/codesys_mcp.py" \
  --root "$PWD/examples" --share A=v1.xml --share B=v2.xml --serve
codex mcp list
```

Указывайте абсолютные пути: клиент может запускать сервер из другой папки. Чтобы отключить сервер от Codex, выполните `codex mcp remove codesys-plcopen` и перезапустите сессию. Настройки для VS Code и других клиентов, а также отзыв доступа к экспорту описаны в [руководстве по подключению](docs/clients.md).

## Команды MCP

| Инструмент | Что показывает | Параметры |
| --- | --- | --- |
| `codesys_catalog` | Доступные экспорты и полноту их разбора | Без параметров |
| `codesys_outline` | POU, переменные, типы, поля, члены перечислений и глобальные списки | `project` |
| `codesys_diff` | Добавленные, удалённые и изменённые декларации | `before`, `after` |
| `codesys_review` | Сводка по изменениям, полноте экспорта и отпечаткам POU без выдачи строк | `before`, `after` |
| `codesys_address_map` | Явные адреса `%I`, `%Q`, `%M` и возможные пересечения переменных в одной области | `project`, `addressing` |

Для списка и сравнения доступны фильтры и разбиение на страницы. Это **частичный структурный индекс**: прежде чем делать выводы, проверьте объём экспорта, полноту разбора и предупреждения. Совпадение индексов не гарантирует, что нативные проекты ведут себя одинаково. Если изменилось только тело POU, могут поменяться оба отпечатка POU. Для вывода об интерфейсе сверяйте объявления переменных и тип результата.

### Как найти пересечения адресов

```sh
python3 -IB codesys_mcp.py --root examples --share IO=addresses.xml \
  --call codesys_address_map --arguments '{"project":"IO","addressing":"byte","overlaps_only":true}'
```

Учебный пример содержит шесть переменных. В ресурсе A пересекаются `%MD0` и `%MB3`, а при байтовой адресации ещё и `%QW1` и `%QX2.3`. С режимом `word` останется только первая пара. Укажите режим из настроек целевого устройства. Если он неизвестен, сравните оба варианта и отметьте неопределённость.

Проверьте `address_status` и `unresolved_addresses` даже при пустом ответе. Чтобы увидеть пропущенные при расчёте адреса и причины, уберите фильтр `overlaps_only`. [Границы расчёта](docs/commands.md#explicit-iec-address-map) зависят от состава экспорта. Сверяйте найденные совпадения с картой I/O в IDE.

### Ограничения

- Не открывает нативные `.project`, `.projectarchive` и `.export`.
- Не запускает IDE, SDK и код ST; не компилирует проект, не моделирует его работу и не проверяет зависимости библиотек или конфигурацию оборудования.
- Не ищет ПЛК, не подключается к контроллерам, не меняет их состояние и не слушает сетевые порты.
- Не возвращает исходные XML и ST, пути в файловой системе и содержимое других файлов.

**Клиент получает имена проектов и областей, символы, типы, адреса IEC, значения перечислений, метаданные и отпечатки.** Сервер работает локально, но клиент может передать результаты облачной модели. Предоставляйте только разрешённые данные. При замене XML или отзыве доступа остановите запущенный сервер.

## Совместимость и документация

| Уровень | Поддержка |
| --- | --- |
| Экспорт | PLCopen XML TC6 `tc6_0200` и `tc6_0201`, включая известные варианты экспорта Application из CODESYS 3.5; для неподдерживаемых структур выводится ограничение полноты |
| Сервер | macOS/Linux, CPython 3.12+ с обновлениями безопасности и Expat ≥2.6.0; нативного запуска под Windows нет |
| MCP | stdio; объявляет 2025-11-25 и согласовывает 2025-06-18, 2025-03-26 и 2024-11-05; без HTTP/SSE |
| Проверка | Проверки структуры на уровне экспорта; для включённых тестов CODESYS не нужен |

- [Как экспортировать и сравнивать одинаковые части проекта](docs/workflow.md)
- [Подключение MCP-клиентов](docs/clients.md), в том числе [Claude Code](docs/clients.md#claude-code)
- [Сравнение подходов: PLCopen MCP, Toolkit и официальный CODESYS MCP](docs/ide-tooling.md)
- [Справочник CLI и инструментов MCP](docs/commands.md)
- [Безопасность и границы доступа](SECURITY.md)
- [Как прислать правки через Pull Request](CONTRIBUTING.md) · [Инструкции для ИИ-агентов](AGENTS.md)
- [Происхождение кода и условия публикации](NOTICE.md) · [История изменений](CHANGELOG.md)

## Локальные проверки

```sh
python3 -IB tests/check.py
python3 -IB tests/check_vendor_application.py
python3 -IB tests/check_stdio.py
python3 -IB tests/check_client_example.py
```

Тесты используют синтетические примеры и запускают реальный процесс MCP через stdio. IDE, сеть и ПЛК не нужны. [Дополнительная проверка через Python MCP SDK](CONTRIBUTING.md#optional-client-check) использует тот же способ запуска.

<details>
<summary>English documentation</summary>

**Review PLC changes offline, before opening a controller session.**

Compare two CODESYS 3.5 PLCopen XML exports in an MCP client or on the command line. See which declarations changed, and whether a POU body has a different fingerprint, without returning the program body to the client.

`local stdio` · `read-only` · `Python standard library` · source-visible

```mermaid
flowchart LR
    A["CODESYS 3.5 IDE"] -->|"Manual PLCopen XML export"| B["Operator-selected files"]
    B -->|"Load once at startup"| C["Offline declaration index"]
    C -->|"Local stdio"| D["MCP client"]
    C -->|"One command, JSON"| E["Terminal"]
```

## Try it in one minute

Download or clone this repository, then open a terminal in its root. Use a currently security-patched CPython on macOS or Linux. The runtime has **no pip dependencies**. The sample XML files are synthetic.

```sh
python3 -IB codesys_mcp.py --root examples --share A=v1.xml --share B=v2.xml \
  --call codesys_diff --arguments '{"before":"A","after":"B"}'
```

Expect four changed rows: `Meter`, its field `Samples`, the function block `Sample`, and its output `Value`. For example, `Samples` changes from `ARRAY[0..3] OF INT` to `ARRAY[0..7] OF DINT`. An aggregate and one of its members can both appear; those are not independent faults.

## Use it in an MCP client

The client launches a child process with the same arguments and `--serve` instead of `--call`. Allocate a separate export folder and share only the exact files the client may read.

```sh
PY="$(command -v python3)"
codex mcp add codesys-plcopen -- "$PY" -IB "$PWD/codesys_mcp.py" \
  --root "$PWD/examples" --share A=v1.xml --share B=v2.xml --serve
codex mcp list
```

Use absolute paths so the host can start the server from another directory. To disconnect it from Codex, run `codex mcp remove codesys-plcopen` and restart the session. See [client setup](docs/clients.md) for VS Code, generic stdio configuration, and how to revoke a snapshot.

## What it can tell you

| Tool | Question it answers | Takes |
| --- | --- | --- |
| `codesys_catalog` | Which snapshots were shared, and what did the parser recognize? | No arguments |
| `codesys_outline` | What POUs, variables, data types, fields, enum members, or globals were indexed? | `project` |
| `codesys_diff` | Which indexed declarations were added, removed, or changed? | `before`, `after` |
| `codesys_review` | What changed in aggregate, how complete is the comparison, and which POU fingerprints changed? | `before`, `after` |
| `codesys_address_map` | Which explicit `%I`, `%Q` and `%M` addresses might overlap in the same scope? | `project`, `addressing` |

Both outline and diff support filters and paging. The result is a **partial structural index**. Always check the export scope, coverage, and warnings before interpreting the result. Unchanged indexed declarations do not imply that two native projects or their behavior are identical. A body-only edit can change both POU fingerprints. Check variable declarations and the return type before reporting an interface change.

For [address review](docs/commands.md#explicit-iec-address-map), set `addressing` to `byte` or `word` according to the target's bit addressing settings. Inspect `address_status` and `unresolved_addresses` before drawing conclusions. Confirm possible overlaps against the I/O mapping in the IDE.

### What it intentionally does not do

- Open native `.project`, `.projectarchive`, or proprietary `.export` files.
- Call the CODESYS SDK, automate the IDE, run Structured Text, compile, simulate, or resolve libraries and hardware configuration.
- Discover or connect to a PLC, make runtime changes, or offer a network listener.
- Return raw XML, Structured Text (ST), filesystem paths, or arbitrary other files.

**The client receives project and owner names, symbols, types, IEC addresses, enum values, metadata, and fingerprints.** A stdio server is local, but its host may send tool results to an online model. Choose exports according to the host's data handling policy. Stop existing processes when sharing changes.

## Compatibility and documentation

| Layer | Scope |
| --- | --- |
| Export | PLCopen XML TC6 `tc6_0200` and `tc6_0201`, including known CODESYS 3.5 application envelopes; unsupported layouts report limited coverage |
| Server | macOS/Linux, CPython 3.12 or later with security updates and Expat ≥2.6.0; no native Windows launcher |
| MCP | stdio; advertises 2025-11-25 and negotiates 2025-06-18, 2025-03-26, and 2024-11-05; no HTTP/SSE |
| Evidence | Source-level tooling; no dependency on CODESYS software to run the included tests |

- [Export and compare like-for-like revisions](docs/workflow.md)
- [Install and configure an MCP client](docs/clients.md), including [Claude Code](docs/clients.md#claude-code)
- [Compare the offline approach with Toolkit and official CODESYS MCP](docs/ide-tooling.md)
- [CLI and tool reference](docs/commands.md)
- [Security and trust boundaries](SECURITY.md)
- [Contribution guide](CONTRIBUTING.md) and [agent instructions](AGENTS.md)
- [Provenance, credits and publication terms](NOTICE.md) and [release notes](CHANGELOG.md)

## Local verification

```sh
python3 -IB tests/check.py
python3 -IB tests/check_vendor_application.py
python3 -IB tests/check_stdio.py
python3 -IB tests/check_client_example.py
```

The test files use synthetic data, start the actual stdio process, and require no IDE, network, or PLC. An [optional Python MCP SDK check](CONTRIBUTING.md#optional-client-check) runs against the same entry point.

</details>
