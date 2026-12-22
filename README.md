# Запоминалка — диктант иностранных слов

![Vibe Coding](https://img.shields.io/badge/Vibe%20Coding-OpenCode%20%2F%20AI-7c3aed?style=for-the-badge)
![Platform](https://img.shields.io/badge/Platform-Windows%20%7C%20Android-2563eb?style=for-the-badge)
![Stack](https://img.shields.io/badge/Stack-Python%20%2B%20Flet-059669?style=for-the-badge)

Кроссплатформенное приложение (Desktop + Android) для изучения иностранных слов **методом диктанта**: ознакомительный раунд, озвучка, умные повторы при ошибках и отдельный режим повторения выученных слов. Сделано на Python + [Flet](https://flet.dev).

## Скачать приложение

[![Скачать для Windows (.exe)](https://img.shields.io/badge/Скачать-Windows%20.exe-0A66C2?style=for-the-badge&logo=windows&logoColor=white)](https://github.com/Timofey-make/Zapominalka/releases/latest/download/Zapominalka.exe)
[![Скачать для Android (.apk)](https://img.shields.io/badge/Скачать-Android%20.apk-3DDC84?style=for-the-badge&logo=android&logoColor=white)](https://github.com/Timofey-make/Zapominalka/releases/latest/download/Zapominalka.apk)

> Кнопки ведут на файлы из **GitHub Releases (latest)**. Если релиз ещё не опубликован, запусти workflow **Build Desktop and Android** или создай тег `v*` — артефакты/релиз соберутся автоматически.

## Что нового

- **Раунд 0 (знакомство):** перед первым диктантом показывается русский и немецкий вариант, звучит озвучка (RU → DE), и пользователь переписывает слово для запоминания.
- **Озвучка (TTS):** в диктанте русское слово озвучивается сразу; при ошибке озвучивается правильный немецкий ответ.
- **Умная работа над ошибками:** мелкая ошибка (опечатка 1-2 буквы, артикль, одно слово в фразе) возвращает слово в очередь **через 1-2 слова**.
- **Вкладка «Выученные (Повторение)»:** стабильные слова собираются отдельно, их можно повторить диктантом или вернуть обратно в изучение.

## Возможности

- **Раунд 0 — знакомство/разминка:** переписывание слова с подсказкой и озвучкой.
- **Основной диктант:** показ + озвучка русского слова, ввод немецкого перевода.
- **Кнопки умлаутов:** `ä ö ü Ä Ö Ü ß` для удобного ввода.
- **Умный повтор мелких ошибок:** быстрое закрепление, пока слово в свежей памяти.
- **Интервальное повторение:** вес/серия правильных ответов влияют на частоту показа.
- **Выученные слова:** отдельный список и запуск диктанта только по выученным.
- **Импорт/экспорт:** код-набор (для мессенджера) и JSON-файл.
- **Сборка:** Windows `.exe` и Android `.apk` через GitHub Actions.

## Как это работает

### Раунд 0 (Знакомство)
- Показываются **и русский, и немецкий** вариант.
- Автоматически озвучивается: сначала русский, потом немецкий.
- Нужно переписать немецкое слово (тренировка памяти и написания).

### Основные раунды
- Показывается русский перевод и озвучивается (TTS RU).
- Пользователь вводит немецкое слово.
- При ошибке показываются русский + правильный немецкий вариант и звучит правильный немецкий (TTS DE).

### Алгоритм ошибок
- **Мелкая ошибка:** опечатка 1-2 символа, ошибка в артикле (`der/die/das`), пропуск/лишний артикль, ошибка в одном слове составной фразы.  
  Действие: слово возвращается в очередь **через 1-2 слова**.
- **Грубая ошибка:** вес слова увеличивается, оно будет встречаться чаще.
- **Правильный ответ:** серия растёт, вес снижается; после серии правильных ответов слово становится стабильно выученным.

## Формат быстрого добавления слов

Одна пара на строке:

```text
der Hund - собака
die Katze - кошка
das Haus - дом
die Straße; улица
lernen = учить
```

Поддерживаются разделители: `-`, `—`, `–`, `;`, `:`, `=`, табуляция.

## Запуск из исходников

### Требования
- Python 3.10+ (рекомендуется 3.12)

### Установка и запуск

```bash
git clone https://github.com/Timofey-make/Zapominalka.git
cd Zapominalka
python -m venv .venv
# Windows:
.venv\Scripts\activate
# Linux/macOS:
# source .venv/bin/activate
pip install -r requirements.txt
flet run main.py
```

## Локальная сборка

### Windows (.exe)

```bash
pip install -r requirements.txt pyinstaller
flet pack main.py --name Zapominalka --add-data "core;core"
```

Готовый файл: `dist/Zapominalka.exe`

### Android (.apk)

Для Android-сборки нужны Flutter + Android SDK + JDK. На Windows это удобнее делать через CI (GitHub Actions) или на машине с настроенным Android SDK.

Локальная команда (если окружение настроено):

```bash
pip install -r requirements.txt
flet build apk --project Zapominalka --product Zapominalka --org com.vibecoding --module-name main
```

## Сборка в GitHub Actions

Workflow: `.github/workflows/build.yml`

- При push в `main/master` и вручную (`workflow_dispatch`) собираются артефакты `Zapominalka.exe` и `Zapominalka.apk`.
- При пуше тега `v*` создаётся GitHub Release с этими файлами.
- Имена файлов в релизе фиксированные, поэтому ссылки `releases/latest/download/...` работают стабильно.

## Структура проекта

```text
.
├── main.py                      # UI Flet: тренировка, слова, выученные, обмен, статистика
├── core/
│   ├── models.py                # Модели данных (Deck/WordEntry)
│   ├── session.py               # Логика раундов, ошибок, повторений, очереди
│   ├── io_utils.py              # Парсинг, JSON, share-code
│   └── storage.py               # Локальное хранение словаря
├── .github/workflows/build.yml  # Сборка Windows + Android
├── requirements.txt
├── pyproject.toml
└── README.md
```

## Примечания

- Прогресс хранится локально на устройстве.
- Озвучка использует онлайн TTS endpoint (нужен интернет). Если интернета нет, тренировка всё равно работает без звука.

## Vibe Coding / OpenCode

Этот проект создан в стиле **Vibe Coding** с помощью AI (OpenCode / LLM): проектирование, код, итерации и CI-настройка выполнялись в интерактивном AI-процессе.
