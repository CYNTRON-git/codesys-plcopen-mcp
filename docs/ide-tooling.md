# Проверка изменений: PLCopen MCP, Toolkit и CODESYS PDE

| Решение | С чем работает | Где применять |
| --- | --- | --- |
| **ЦИНТРОН CODESYS PLCopen MCP** | Явно разрешённые экспорты PLCopen XML. Сравнивает структурный индекс и отпечатки; не запускает IDE и не меняет проекты. | Быстрый обзор правок в Git или MCP-клиенте на macOS/Linux, без установки IDE на компьютер ревьюера. |
| [**CODESYS MCP Toolkit**](https://github.com/johannesPettersson80/codesys-mcp-toolkit) | Windows, Node.js 20+, CODESYS 3.5 с дополнением Scripting. По документации автора работает через запущенную IDE, может редактировать нативный проект, компилировать и запускать встроенный симулятор. | Инженерные эксперименты на отдельной копии. В проверенной авторами матрице есть SP21/SP22, а SP14 не заявлен. Код проекта опубликован под [MIT](https://github.com/johannesPettersson80/codesys-mcp-toolkit/blob/main/LICENSE); лицензии сторонних компонентов и самой IDE проверяются отдельно. |
| [**Официальный CODESYS Development System MCP Server**](https://store.codesys.com/en/codesys-mcp-server.html) | Дополнение IDE, для которого требуется PDE. Минимум по карточке продукта: 3.5.22.10. В версии 1.2 CODESYS документирует также операции с подключённым контроллером. | Отдельная квалификация на поддерживаемой версии, с собственными разрешениями и контролем доступа. Это не замена локальному просмотру экспортов. |

В [статье ControlByte](https://controlbyte.tech/blog/codesys-mcp-server-claude-ai-plc/) показана ранняя схема настройки Toolkit. Требования к среде и команды берите из [актуального README](https://github.com/johannesPettersson80/codesys-mcp-toolkit#readme) и [справочника Toolkit](https://github.com/johannesPettersson80/codesys-mcp-toolkit/blob/main/docs/reference.md). Данные об официальном сервере сверяйте с [описанием релиза CODESYS](https://www.codesys.com/ecosystem/release-lifecycle/releases-updates/development-system-mcp-server/). Эти два внешних сервера не требуются для работы нашего инструмента и не запускались для этой проверки.

## Что перенесено в наш процесс

В [справочнике Toolkit](https://github.com/kjum4n/codesys-mcp-toolkit/blob/3bf309e6c02b677c82c5fe344d949dedff32153e/docs/reference.md) команды `get_devices` и `device_parameters` показывают привязки каналов через IDE. Для офлайн-проверки мы самостоятельно реализовали [`codesys_address_map`](commands.md#explicit-iec-address-map). Он ищет пересечения явных IEC-адресов в декларациях PLCopen XML. Автоматические назначения и привязки из дерева устройств требуют отдельной сверки.

1. **Снимок до и после.** Работайте на копиях проекта. Экспортируйте одинаковые объекты через [Export PLCopenXML](https://content.helpme-codesys.com/en/CODESYS%20Development%20System/_cds_cmd_export_plcopenxml.html). Запишите версию IDE и параметры экспорта. Для SP14 оценивайте пригодность конкретного экспорта, не обновляйте нативный проект только ради сравнения.
2. **Короткая сводка, затем детали.** Сначала вызовите `codesys_catalog` и `codesys_review`, проверьте хеши, области экспорта и предупреждения. Затем через `codesys_diff` откройте нужные строки. Если изменился только отпечаток тела POU, не называйте это изменением интерфейса или поведения.
3. **Согласование с доказательствами.** В PR фиксируйте вердикт по экспорту отдельно от результатов сборки и симуляции. Для приёмки отдельно сверяйте задачи и их циклы, карту I/O, библиотеки, HMI и аварии: офлайн-сводка их не подтверждает. `SOURCE` и `native_build: NOT_RUN` не означают, что проект компилируется или проверен на контроллере. Не добавляйте реальные XML, пути или отчёты в публичный PR.

Не переносили автоматическое редактирование, HMI, удаление объектов, сборку и доступ к симулятору или к контроллерам. Для проектов SP14 используйте нашу проверку XML и вашу штатную среду для отдельной сборки. См. [настройку Claude Code](clients.md#claude-code) и [справочник](commands.md).

<details>
<summary>English translation</summary>

# Review workflow: PLCopen MCP, Toolkit and CODESYS PDE

The [Toolkit reference](https://github.com/kjum4n/codesys-mcp-toolkit/blob/3bf309e6c02b677c82c5fe344d949dedff32153e/docs/reference.md) documents channel bindings via `get_devices` and `device_parameters`. Our independently implemented [`codesys_address_map`](commands.md#explicit-iec-address-map) checks explicit PLCopen declaration addresses for overlaps. Automatic assignments and mappings in the IDE still need separate review.

- **CYNTRON CODESYS PLCopen MCP** reviews explicitly allowlisted PLCopen XML on macOS/Linux. It does not launch an IDE or modify projects.
- The [community Toolkit](https://github.com/johannesPettersson80/codesys-mcp-toolkit) is [MIT-licensed](https://github.com/johannesPettersson80/codesys-mcp-toolkit/blob/main/LICENSE). Its documentation describes a native Windows IDE session with editing, compilation and built-in simulation; authors list SP21/SP22 tests, not SP14. Consult the current upstream documentation rather than copying old setup commands from the ControlByte tutorial.
- The [official CODESYS MCP Server](https://store.codesys.com/en/codesys-mcp-server.html) requires PDE; the product page lists 3.5.22.10 as the minimum. The [CODESYS 1.2 release notes](https://www.codesys.com/ecosystem/release-lifecycle/releases-updates/development-system-mcp-server/) document online features as well. Neither external server is a dependency or was run for this change.

Use matching exports from project copies, check scope, warnings and hashes, get a summary with `codesys_review`, then inspect specific rows with `codesys_diff`. Report native build and simulator results separately, and keep real XML and internal paths out of public PRs. For SP14, assess each export and build in the normal engineering environment; do not upgrade originals just to compare revisions. Editing, HMI, compile, simulation and controller operations remain outside this offline server.

</details>
