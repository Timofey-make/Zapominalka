import flet as ft
from core import (
    Deck, WordEntry, RoundState,
    merge_into_deck, parse_bulk_text, export_deck_json, import_deck_json,
    encode_share_code, decode_share_code, deck_to_plain_text,
    load_deck, save_deck,
)


UMLAUTS = ["ä", "ö", "ü", "Ä", "Ö", "Ü", "ß"]


def main(page: ft.Page):
    page.title = "Запоминалка — диктант слов"
    page.theme_mode = ft.ThemeMode.SYSTEM
    page.padding = 0
    page.window_min_width = 420
    page.window_min_height = 700
    page.theme = ft.Theme(color_scheme_seed="indigo")
    page.dark_theme = ft.Theme(color_scheme_seed="indigo")

    deck: Deck = load_deck()
    session = RoundState(deck=deck)
    session.ensure_round()

    # ---- shared helpers ----
    def persist():
        save_deck(deck)

    def snack(msg: str, color=None):
        page.snack_bar = ft.SnackBar(ft.Text(msg), bgcolor=color)
        page.snack_bar.open = True
        page.update()

    def set_status(msg: str, color=None):
        status_text.value = msg
        status_text.color = color
        page.update()

    # ---- TRAINING TAB ----
    prompt_label = ft.Text("", size=14, color=ft.Colors.ON_SURFACE_VARIANT)
    prompt_word = ft.Text("", size=34, weight=ft.FontWeight.BOLD, selectable=True, text_align=ft.TextAlign.CENTER)
    answer_field = ft.TextField(
        label="Введите перевод",
        autofocus=True,
        text_align=ft.TextAlign.CENTER,
        text_size=20,
        on_submit=lambda e: check_answer(),
        expand=True,
    )
    feedback_icon = ft.Icon(name=ft.Icons.INFO_OUTLINE, color=ft.Colors.OUTLINE, size=28)
    feedback_text = ft.Text("Введите ответ и нажмите «Проверить».", size=15, selectable=True)
    feedback_panel = ft.Container(
        content=ft.Row([feedback_icon, ft.Container(feedback_text, expand=True)], vertical_alignment=ft.CrossAxisAlignment.START),
        padding=14,
        border_radius=12,
        bgcolor=ft.Colors.with_opacity(0.06, ft.Colors.ON_SURFACE),
    )

    round_progress = ft.ProgressBar(value=0, height=8, border_radius=4)
    round_info = ft.Text("", size=13, color=ft.Colors.ON_SURFACE_VARIANT)
    stats_row = ft.Text("", size=13, color=ft.Colors.ON_SURFACE_VARIANT)

    def umlaut_button(ch: str):
        def on_click(e):
            # insert at cursor (append if no cursor info)
            val = answer_field.value or ""
            pos = answer_field.cursor_position
            if pos is None or pos < 0 or pos > len(val):
                pos = len(val)
            answer_field.value = val[:pos] + ch + val[pos:]
            answer_field.cursor_position = pos + len(ch)
            answer_field.focus()
            page.update()
        return ft.OutlinedButton(ch, on_click=on_click, width=44, height=40, style=ft.ButtonStyle(padding=0))

    umlaut_row = ft.Row([umlaut_button(c) for c in UMLAUTS], wrap=True, spacing=6, run_spacing=6, alignment=ft.MainAxisAlignment.CENTER)

    def refresh_training():
        w = session.current_word()
        st = session.stats()
        if not deck.words:
            prompt_label.value = "Словарь пуст"
            prompt_word.value = "Добавьте слова во вкладке «Слова»"
            answer_field.disabled = True
            check_btn.disabled = True
            feedback_icon.name = ft.Icons.INFO_OUTLINE
            feedback_icon.color = ft.Colors.OUTLINE
            feedback_text.value = "Добавьте слова во вкладке «Слова»."
            feedback_panel.bgcolor = ft.Colors.with_opacity(0.06, ft.Colors.ON_SURFACE)
        else:
            if w is None:
                session.ensure_round()
                w = session.current_word()
            if w is not None:
                if st["complete"]:
                    prompt_label.value = f"Цель достигнута ({st['progress_pct']}%) · можно продолжить лёгкое повторение"
                else:
                    prompt_label.value = f"Переведите на {deck.lang_term.lower()}:"
                prompt_word.value = w.translation
                answer_field.disabled = False
                check_btn.disabled = False
                if st["complete"]:
                    feedback_icon.name = ft.Icons.CELEBRATION
                    feedback_icon.color = ft.Colors.GREEN
                    feedback_text.value = (
                        f"Стабильно выучено {st['stable']} из {st['total']} слов ({st['progress_pct']}%). "
                        f"Можно закончить или продолжить: освоенные слова иногда будут повторяться."
                    )
                    feedback_panel.bgcolor = ft.Colors.with_opacity(0.12, ft.Colors.GREEN)
            else:
                prompt_label.value = "Нет слов для тренировки"
                prompt_word.value = "Добавьте слова во вкладке «Слова»"
                answer_field.disabled = True
                check_btn.disabled = True
        # progress
        total_r = st["round_total"]
        pos_r = max(0, st["round_pos"] - 1) if st["round_pos"] else 0
        round_progress.value = (pos_r / total_r) if total_r else 0
        round_info.value = f"Круг {st['round']} · слово {min(st['round_pos'] if st['round_pos'] else (1 if total_r else 0), total_r)} из {total_r}" if total_r else f"Круг {st['round']}"
        stats_row.value = (
            f"Всего: {st['total']} · Стабильно: {st['stable']} ({st['progress_pct']}%) · "
            f"Учим: {st['learning']} · Цель: {st['target_pct']}%"
        )
        page.update()

    def show_result(res: dict):
        if res.get("correct"):
            feedback_icon.name = ft.Icons.CHECK_CIRCLE
            feedback_icon.color = ft.Colors.GREEN
            feedback_text.value = f"Верно!  {res['expected']}"
            feedback_panel.bgcolor = ft.Colors.with_opacity(0.12, ft.Colors.GREEN)
        else:
            feedback_icon.name = ft.Icons.CANCEL
            feedback_icon.color = ft.Colors.RED
            # highlight diff
            expected = res["expected"]
            given = (res.get("given") or "").strip()
            diff = build_diff_hint(given, expected)
            feedback_text.value = f"Неверно.\nПравильно: {expected}\nВы ввели: {given if given else '—'}{diff}"
            feedback_panel.bgcolor = ft.Colors.with_opacity(0.10, ft.Colors.RED)
        page.update()

    def build_diff_hint(given: str, expected: str) -> str:
        if not given:
            return ""
        # simple char-level hint
        marks = []
        maxlen = max(len(given), len(expected))
        for i in range(maxlen):
            g = given[i] if i < len(given) else ""
            e = expected[i] if i < len(expected) else ""
            marks.append("✓" if g == e else "·")
        hint = "".join(marks)
        if "·" in hint:
            return f"\nПодсказка (посимвольно): {hint}"
        return ""

    def check_answer(e=None):
        if not session.current_word():
            return
        ans = answer_field.value or ""
        res = session.submit_answer(ans)
        if res.get("ok"):
            persist()
            show_result(res)
            answer_field.value = ""
            refresh_training()
            answer_field.focus()
        page.update()

    def skip_word(e=None):
        # treat skip as wrong but don't count as typed answer? simpler: mark wrong with empty
        if not session.current_word():
            return
        res = session.submit_answer("")
        if res.get("ok"):
            persist()
            show_result(res)
            answer_field.value = ""
            refresh_training()
            answer_field.focus()

    def reveal_answer(e=None):
        w = session.current_word()
        if not w:
            return
        feedback_icon.name = ft.Icons.VISIBILITY
        feedback_icon.color = ft.Colors.BLUE
        feedback_text.value = f"Ответ: {w.term}"
        feedback_panel.bgcolor = ft.Colors.with_opacity(0.10, ft.Colors.BLUE)
        answer_field.value = w.term
        answer_field.focus()
        page.update()

    check_btn = ft.FilledButton("Проверить", icon=ft.Icons.CHECK, on_click=check_answer)
    skip_btn = ft.TextButton("Пропустить", icon=ft.Icons.SKIP_NEXT, on_click=skip_word)
    reveal_btn = ft.TextButton("Показать ответ", icon=ft.Icons.VISIBILITY, on_click=reveal_answer)

    training_view = ft.Container(
        content=ft.Column(
            [
                ft.Text("Режим диктанта", size=22, weight=ft.FontWeight.BOLD),
                round_info,
                round_progress,
                stats_row,
                ft.Container(height=8),
                ft.Container(
                    content=ft.Column(
                        [prompt_label, prompt_word],
                        horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                        spacing=6,
                    ),
                    alignment=ft.alignment.center,
                    padding=20,
                    border_radius=16,
                    bgcolor=ft.Colors.with_opacity(0.05, ft.Colors.PRIMARY),
                ),
                ft.Container(height=6),
                ft.Row([answer_field], alignment=ft.MainAxisAlignment.CENTER),
                umlaut_row,
                ft.Row([check_btn, skip_btn, reveal_btn], alignment=ft.MainAxisAlignment.CENTER, wrap=True),
                feedback_panel,
            ],
            spacing=10,
            scroll=ft.ScrollMode.AUTO,
            expand=True,
        ),
        padding=20,
        expand=True,
    )

    # ---- WORDS TAB ----
    deck_name_field = ft.TextField(label="Название набора", value=deck.name, dense=True)
    lang_term_field = ft.TextField(label="Язык слова (ответ)", value=deck.lang_term, dense=True, width=200)
    lang_trans_field = ft.TextField(label="Язык подсказки", value=deck.lang_translation, dense=True, width=200)

    bulk_field = ft.TextField(
        label="Массовая вставка (каждая строка: слово - перевод)",
        multiline=True,
        min_lines=5,
        max_lines=10,
        hint_text="der Hund - собака\ndie Katze - кошка\nApfel; яблоко",
    )
    status_text = ft.Text("", size=13)

    words_list = ft.Column(spacing=4, scroll=ft.ScrollMode.AUTO, height=260)

    def refresh_words_list():
        words_list.controls.clear()
        if not deck.words:
            words_list.controls.append(ft.Text("Список пуст. Добавьте слова выше.", color=ft.Colors.ON_SURFACE_VARIANT))
        else:
            for w in deck.words[:300]:
                badge = ft.Container(
                    ft.Text("освоено" if w.mastered else f"вес {w.weight}", size=11),
                    padding=ft.padding.symmetric(horizontal=8, vertical=2),
                    border_radius=10,
                    bgcolor=ft.Colors.with_opacity(0.12, ft.Colors.GREEN if w.mastered else ft.Colors.AMBER),
                )
                def make_delete(word_id):
                    def _del(e):
                        nonlocal deck
                        deck.words = [x for x in deck.words if x.id != word_id]
                        session.queue = []
                        session.current_id = None
                        session.ensure_round()
                        persist()
                        refresh_words_list()
                        refresh_training()
                        snack("Слово удалено")
                    return _del
                words_list.controls.append(
                    ft.Container(
                        ft.Row(
                            [
                                ft.Text(f"{w.term}", weight=ft.FontWeight.W_500, expand=True, selectable=True),
                                ft.Text(f"{w.translation}", color=ft.Colors.ON_SURFACE_VARIANT, expand=True, selectable=True),
                                badge,
                                ft.IconButton(ft.Icons.DELETE_OUTLINE, icon_color=ft.Colors.RED_300, tooltip="Удалить", on_click=make_delete(w.id)),
                            ],
                            vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        ),
                        padding=ft.padding.symmetric(horizontal=8, vertical=2),
                        border_radius=8,
                    )
                )
            if len(deck.words) > 300:
                words_list.controls.append(ft.Text(f"... и ещё {len(deck.words)-300} слов", italic=True))
        page.update()

    def save_deck_meta(e=None):
        deck.name = (deck_name_field.value or "Мой словарь").strip() or "Мой словарь"
        deck.lang_term = (lang_term_field.value or "Иностранный").strip()
        deck.lang_translation = (lang_trans_field.value or "Русский").strip()
        answer_field.label = f"Введите перевод ({deck.lang_term.lower()})"
        persist()
        refresh_training()
        snack("Настройки набора сохранены", ft.Colors.GREEN)

    def add_bulk(e=None):
        text = bulk_field.value or ""
        pairs = parse_bulk_text(text)
        if not pairs:
            snack("Не найдено ни одной пары. Формат: слово - перевод", ft.Colors.RED)
            return
        added = merge_into_deck(deck, text)
        session.queue = []
        session.current_id = None
        session.ensure_round()
        persist()
        bulk_field.value = ""
        refresh_words_list()
        refresh_training()
        snack(f"Добавлено: {added} (всего в наборе: {len(deck.words)})", ft.Colors.GREEN)

    def clear_all_words(e=None):
        def confirm_delete(ev):
            deck.words.clear()
            session.queue = []
            session.current_id = None
            session.round_index = 1
            persist()
            refresh_words_list()
            refresh_training()
            dlg.open = False
            page.update()
            snack("Словарь очищен")
        def cancel(ev):
            dlg.open = False
            page.update()
        dlg = ft.AlertDialog(
            title=ft.Text("Очистить словарь?"),
            content=ft.Text("Все слова и прогресс будут удалены. Это действие нельзя отменить."),
            actions=[ft.TextButton("Отмена", on_click=cancel), ft.FilledButton("Удалить", on_click=confirm_delete, bgcolor=ft.Colors.RED)],
        )
        page.dialog = dlg
        dlg.open = True
        page.update()

    def reset_progress(e=None):
        session.reset_progress()
        persist()
        refresh_words_list()
        refresh_training()
        snack("Прогресс сброшен", ft.Colors.BLUE)

    words_view = ft.Container(
        content=ft.Column(
            [
                ft.Text("Слова и набор", size=22, weight=ft.FontWeight.BOLD),
                deck_name_field,
                ft.Row([lang_term_field, lang_trans_field], wrap=True),
                ft.Row([ft.FilledTonalButton("Сохранить настройки набора", icon=ft.Icons.SAVE, on_click=save_deck_meta)], wrap=True),
                ft.Divider(),
                ft.Text("Добавить слова", size=16, weight=ft.FontWeight.W_600),
                ft.Text("Разделители:  -  —  ;  :  =  или табуляция. Одна пара на строку.", size=12, color=ft.Colors.ON_SURFACE_VARIANT),
                bulk_field,
                ft.Row([
                    ft.FilledButton("Добавить в набор", icon=ft.Icons.ADD, on_click=add_bulk),
                    ft.OutlinedButton("Сбросить прогресс", icon=ft.Icons.REFRESH, on_click=reset_progress),
                    ft.OutlinedButton("Очистить словарь", icon=ft.Icons.DELETE_FOREVER, on_click=clear_all_words),
                ], wrap=True, spacing=8),
                ft.Divider(),
                ft.Text(f"Слова в наборе", size=16, weight=ft.FontWeight.W_600),
                words_list,
            ],
            spacing=10,
            scroll=ft.ScrollMode.AUTO,
            expand=True,
        ),
        padding=20,
        expand=True,
    )

    # ---- SYNC / SHARE TAB ----
    share_code_field = ft.TextField(
        label="Код списка (для переноса через мессенджер)",
        multiline=True,
        min_lines=4,
        max_lines=8,
        read_only=False,
        hint_text="Нажмите «Сгенерировать код», скопируйте и отправьте себе в мессенджер",
    )
    include_progress_switch = ft.Switch(label="Включить прогресс изучения в код/файл", value=True)

    def generate_share_code(e=None):
        try:
            share_code_field.value = encode_share_code(deck, include_progress=include_progress_switch.value)
            page.update()
            snack("Код сгенерирован", ft.Colors.GREEN)
        except Exception as ex:
            snack(f"Ошибка генерации: {ex}", ft.Colors.RED)

    def copy_share_code(e=None):
        if not share_code_field.value:
            generate_share_code()
        page.set_clipboard(share_code_field.value or "")
        snack("Код скопирован в буфер обмена", ft.Colors.GREEN)

    async def paste_share_code(e=None):
        try:
            text = await page.get_clipboard_async()
        except Exception:
            text = page.get_clipboard() if hasattr(page, "get_clipboard") else None
        # Flet sync/async clipboard differs by version; handle both
        if text is None:
            # try sync fallback
            try:
                text = page.get_clipboard()
            except Exception:
                text = None
        if not text:
            snack("Буфер обмена пуст или недоступен. Вставьте код вручную.", ft.Colors.AMBER)
            return
        share_code_field.value = text
        page.update()
        snack("Вставлено из буфера обмена")

    def import_from_code(e=None):
        code = (share_code_field.value or "").strip()
        if not code:
            snack("Вставьте код списка в поле выше", ft.Colors.RED)
            return
        try:
            new_deck = decode_share_code(code)
            if not new_deck.words:
                snack("В коде не найдено слов", ft.Colors.RED)
                return
            apply_imported_deck(new_deck)
        except Exception as ex:
            snack(f"Не удалось прочитать код: {ex}", ft.Colors.RED)

    def apply_imported_deck(new_deck: Deck):
        nonlocal deck, session
        deck.name = new_deck.name or deck.name
        deck.lang_term = new_deck.lang_term or deck.lang_term
        deck.lang_translation = new_deck.lang_translation or deck.lang_translation
        deck.words = new_deck.words
        deck.version = new_deck.version
        session = RoundState(deck=deck)
        session.ensure_round()
        deck_name_field.value = deck.name
        lang_term_field.value = deck.lang_term
        lang_trans_field.value = deck.lang_translation
        answer_field.label = f"Введите перевод ({deck.lang_term.lower()})"
        persist()
        refresh_words_list()
        refresh_training()
        refresh_stats()
        snack(f"Импортировано слов: {len(deck.words)}", ft.Colors.GREEN)

    # File pickers
    def on_save_file_result(e: ft.FilePickerResultEvent):
        if not e.path:
            return
        path = e.path
        try:
            data = export_deck_json(deck, include_progress=include_progress_switch.value)
            # ensure extension
            if not (path.lower().endswith(".json") or path.lower().endswith(".txt")):
                path = path + ".json"
            with open(path, "w", encoding="utf-8") as f:
                f.write(data)
            snack(f"Файл сохранён: {path}", ft.Colors.GREEN)
        except Exception as ex:
            snack(f"Ошибка сохранения: {ex}", ft.Colors.RED)

    def on_open_file_result(e: ft.FilePickerResultEvent):
        if not e.files:
            return
        f = e.files[0]
        try:
            if f.path:
                with open(f.path, "r", encoding="utf-8") as fh:
                    content = fh.read()
            else:
                # on some platforms (web/android) path may be unavailable; use bytes if present
                snack("Не удалось получить путь к файлу на этой платформе. Используйте импорт через код/буфер.", ft.Colors.AMBER)
                return
            new_deck = import_deck_json(content)
            apply_imported_deck(new_deck)
        except Exception as ex:
            snack(f"Ошибка импорта: {ex}", ft.Colors.RED)

    save_picker = ft.FilePicker(on_result=on_save_file_result)
    open_picker = ft.FilePicker(on_result=on_open_file_result)
    page.overlay.extend([save_picker, open_picker])

    def export_to_file(e=None):
        default_name = (deck.name or "slovar").replace(" ", "_") + ".json"
        save_picker.save_file(dialog_title="Сохранить словарь", file_name=default_name, allowed_extensions=["json", "txt"])

    def import_from_file(e=None):
        open_picker.pick_files(dialog_title="Открыть словарь", allowed_extensions=["json", "txt"], allow_multiple=False)

    def copy_plain_text(e=None):
        page.set_clipboard(deck_to_plain_text(deck))
        snack("Список слов скопирован как текст", ft.Colors.GREEN)

    sync_view = ft.Container(
        content=ft.Column(
            [
                ft.Text("Перенос между устройствами", size=22, weight=ft.FontWeight.BOLD),
                ft.Text(
                    "Самый быстрый способ: сгенерируйте код, скопируйте его и отправьте себе в «Избранное» в Telegram/мессенджере. "
                    "На другом устройстве вставьте код и нажмите «Импортировать».",
                    size=13, color=ft.Colors.ON_SURFACE_VARIANT,
                ),
                include_progress_switch,
                ft.Row([
                    ft.FilledButton("Сгенерировать код", icon=ft.Icons.QR_CODE_2, on_click=generate_share_code),
                    ft.OutlinedButton("Копировать код", icon=ft.Icons.COPY, on_click=copy_share_code),
                    ft.OutlinedButton("Вставить из буфера", icon=ft.Icons.CONTENT_PASTE, on_click=paste_share_code),
                ], wrap=True, spacing=8),
                share_code_field,
                ft.Row([
                    ft.FilledTonalButton("Импортировать из кода", icon=ft.Icons.DOWNLOAD, on_click=import_from_code),
                ], wrap=True),
                ft.Divider(),
                ft.Text("Файл (JSON)", size=16, weight=ft.FontWeight.W_600),
                ft.Text("Удобно для резервной копии или передачи файлом.", size=13, color=ft.Colors.ON_SURFACE_VARIANT),
                ft.Row([
                    ft.FilledButton("Экспорт в файл", icon=ft.Icons.SAVE_ALT, on_click=export_to_file),
                    ft.OutlinedButton("Импорт из файла", icon=ft.Icons.FILE_OPEN, on_click=import_from_file),
                    ft.OutlinedButton("Копировать как текст", icon=ft.Icons.TEXT_SNIPPET, on_click=copy_plain_text),
                ], wrap=True, spacing=8),
            ],
            spacing=10,
            scroll=ft.ScrollMode.AUTO,
            expand=True,
        ),
        padding=20,
        expand=True,
    )

    # ---- STATS TAB ----
    stats_summary = ft.Text("", size=14)
    hard_words_column = ft.Column(spacing=4)

    def refresh_stats():
        st = session.stats()
        stats_summary.value = (
            f"Набор: {deck.name}\n"
            f"Всего слов: {st['total']}\n"
            f"Стабильно выучено: {st['stable']} ({st['progress_pct']}%)\n"
            f"В изучении: {st['learning']}\n"
            f"Цель сессии: {st['target_pct']}% слов по {st['stable_streak']} верных подряд\n"
            f"Текущий круг: {st['round']}"
        )
        hard_words_column.controls.clear()
        hard = st["hard"]
        if not hard:
            hard_words_column.controls.append(ft.Text("Сложных слов пока нет — отличная работа!", color=ft.Colors.GREEN))
        else:
            hard_words_column.controls.append(ft.Text("Слова, которые ещё стоит подучить:", weight=ft.FontWeight.W_600))
            for w in hard:
                hard_words_column.controls.append(
                    ft.Row([
                        ft.Text(w.term, expand=True, weight=ft.FontWeight.W_500),
                        ft.Text(w.translation, expand=True, color=ft.Colors.ON_SURFACE_VARIANT),
                        ft.Text(f"серия: {w.correct_streak}/{st['stable_streak']}", size=12),
                        ft.Text(f"ошибок: {w.total_wrong}", size=12, color=ft.Colors.RED_300),
                        ft.Text(f"вес: {w.weight}", size=12),
                    ])
                )
        page.update()

    stats_view = ft.Container(
        content=ft.Column(
            [
                ft.Text("Статистика", size=22, weight=ft.FontWeight.BOLD),
                ft.Container(stats_summary, padding=12, border_radius=12, bgcolor=ft.Colors.with_opacity(0.05, ft.Colors.PRIMARY)),
                ft.Divider(),
                hard_words_column,
                ft.Container(height=10),
                ft.Text("Как работает «умное повторение»", size=16, weight=ft.FontWeight.W_600),
                ft.Text(
                    "• Каждое слово имеет вес (1–6). Чем больше вес, тем чаще оно попадается в круге.\n"
                    "• Верный ответ: вес уменьшается, серия правильных ответов растёт.\n"
                    "• 4 верных ответа подряд — слово считается стабильным, но иногда всё равно повторяется для закрепления.\n"
                    "• Ошибка: вес увеличивается, серия сбрасывается, слово возвращается в следующих кругах чаще.\n"
                    "• Цель сессии: примерно 90% слов стабильны (по 4 верных подряд). После этого можно закончить или продолжить лёгкое повторение.\n"
                    "• Прогресс сохраняется локально и может быть перенесён кодом/файлом.",
                    size=13,
                    color=ft.Colors.ON_SURFACE_VARIANT,
                ),
            ],
            spacing=10,
            scroll=ft.ScrollMode.AUTO,
            expand=True,
        ),
        padding=20,
        expand=True,
    )

    # ---- App shell ----
    def on_nav_change(e):
        idx = e.control.selected_index
        body.content = views[idx]
        if idx == 0:
            refresh_training()
        elif idx == 1:
            refresh_words_list()
        elif idx == 2:
            pass
        elif idx == 3:
            refresh_stats()
        page.update()

    def toggle_theme(e):
        page.theme_mode = ft.ThemeMode.DARK if page.theme_mode in (ft.ThemeMode.LIGHT, ft.ThemeMode.SYSTEM) else ft.ThemeMode.LIGHT
        theme_btn.icon = ft.Icons.DARK_MODE if page.theme_mode == ft.ThemeMode.LIGHT else ft.Icons.LIGHT_MODE
        page.update()

    theme_btn = ft.IconButton(ft.Icons.DARK_MODE, tooltip="Переключить тему", on_click=toggle_theme)

    views = [training_view, words_view, sync_view, stats_view]
    body = ft.Container(content=training_view, expand=True)

    page.appbar = ft.AppBar(
        title=ft.Text("Запоминалка"),
        center_title=False,
        bgcolor=ft.Colors.SURFACE_CONTAINER_HIGHEST,
        actions=[
            theme_btn,
            ft.IconButton(ft.Icons.INFO_OUTLINE, tooltip="О приложении", on_click=lambda e: show_about()),
        ],
    )

    def show_about():
        dlg = ft.AlertDialog(
            title=ft.Text("Запоминалка"),
            content=ft.Text(
                "Тренажёр слов методом диктанта с интервальным повторением.\n\n"
                "• Вводите перевод слова — приложение проверяет и считает ошибки.\n"
                "• Ошибочные слова чаще попадаются в следующих кругах.\n"
                "• Переносите наборы между ПК и телефоном через код или файл.\n\n"
                "Vibe Coding проект (собрано с помощью AI / OpenCode).",
                size=13,
            ),
            actions=[ft.TextButton("Закрыть", on_click=lambda e: close_dlg())],
        )
        def close_dlg():
            dlg.open = False
            page.update()
        page.dialog = dlg
        dlg.open = True
        page.update()

    page.navigation_bar = ft.NavigationBar(
        selected_index=0,
        on_change=on_nav_change,
        destinations=[
            ft.NavigationBarDestination(icon=ft.Icons.SCHOOL_OUTLINED, selected_icon=ft.Icons.SCHOOL, label="Тренировка"),
            ft.NavigationBarDestination(icon=ft.Icons.LIST_ALT_OUTLINED, selected_icon=ft.Icons.LIST_ALT, label="Слова"),
            ft.NavigationBarDestination(icon=ft.Icons.SYNC_ALT_OUTLINED, selected_icon=ft.Icons.SYNC_ALT, label="Перенос"),
            ft.NavigationBarDestination(icon=ft.Icons.INSIGHTS_OUTLINED, selected_icon=ft.Icons.INSIGHTS, label="Статистика"),
        ],
    )

    page.add(body)
    refresh_training()
    refresh_words_list()
    refresh_stats()


if __name__ == "__main__":
    ft.app(target=main)
