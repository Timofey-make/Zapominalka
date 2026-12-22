import asyncio
import flet as ft
from flet_audio import Audio, AudioState
from core import (
    Deck, WordEntry, RoundState,
    merge_into_deck, parse_bulk_text, export_deck_json, import_deck_json,
    encode_share_code, decode_share_code, deck_to_plain_text,
    load_deck, save_deck,
)
from core.session import is_stable, STABLE_STREAK
from core.tts import synthesize_mp3_bytes


UMLAUTS = ["ä", "ö", "ü", "Ä", "Ö", "Ü", "ß"]


def main(page: ft.Page):
    page.title = "Запоминалка - диктант слов"
    page.theme_mode = ft.ThemeMode.SYSTEM
    page.padding = 0
    page.window.min_width = 420
    page.window.min_height = 720
    page.theme = ft.Theme(color_scheme_seed="indigo")
    page.dark_theme = ft.Theme(color_scheme_seed="indigo")

    deck: Deck = load_deck()
    session = RoundState(deck=deck)
    session.ensure_round()


    clipboard = ft.Clipboard()
    tts_enabled = {"value": True}
    tts_queue: list[tuple[str, str]] = []
    tts_seq = {"value": 0}

    async def _play_tts_async(text: str, lang: str, seq: int):
        if not tts_enabled["value"] or seq != tts_seq["value"]:
            return
        try:
            mp3 = await asyncio.to_thread(synthesize_mp3_bytes, text, lang)
            if not mp3 or seq != tts_seq["value"] or not tts_enabled["value"]:
                return
            audio.src = mp3
            audio.update()
            await audio.play()
        except Exception:
            return

    def on_audio_state(e):
        try:
            state = getattr(e, "state", None)
        except Exception:
            state = None
        if state == AudioState.COMPLETED and tts_queue:
            nxt = tts_queue.pop(0)
            page.run_task(_play_tts_async, nxt[0], nxt[1], tts_seq["value"])

    audio = Audio(autoplay=False, on_state_change=on_audio_state)

    def _play_tts(text: str, lang: str):
        if not tts_enabled["value"] or not text or not text.strip():
            return
        tts_seq["value"] += 1
        page.run_task(_play_tts_async, text, lang, tts_seq["value"])

    async def _stop_audio_async():
        try:
            await audio.pause()
        except Exception:
            pass

    def stop_audio():
        tts_seq["value"] += 1
        tts_queue.clear()
        page.run_task(_stop_audio_async)

    def speak(text: str, lang: str):
        tts_queue.clear()
        _play_tts(text, lang)

    def speak_sequence(items):
        tts_queue.clear()
        if not tts_enabled["value"] or not items:
            return
        first = items[0]
        tts_queue.extend(items[1:])
        _play_tts(first[0], first[1])
    def speak_current_word(auto=False):
        w = session.current_word()
        if not w:
            return
        if session.mode == "intro":
            speak_sequence([(w.translation, "ru"), (w.term, "de")])
        else:
            speak(w.translation, "ru")

    # ---- shared helpers ----
    def persist():
        save_deck(deck)

    def snack(msg: str, color=None):
        try:
            page.show_dialog(ft.SnackBar(ft.Text(msg), bgcolor=color))
        except Exception:
            pass

    # ---- TRAINING TAB ----
    mode_label = ft.Text("", size=13, weight=ft.FontWeight.W_600, color=ft.Colors.PRIMARY)
    prompt_label = ft.Text("", size=14, color=ft.Colors.ON_SURFACE_VARIANT)
    prompt_word = ft.Text("", size=34, weight=ft.FontWeight.BOLD, selectable=True, text_align=ft.TextAlign.CENTER)
    answer_hint = ft.Text("", size=18, color=ft.Colors.ON_SURFACE_VARIANT, selectable=True, text_align=ft.TextAlign.CENTER)
    answer_field = ft.TextField(
        label="Введите перевод",
        autofocus=True,
        text_align=ft.TextAlign.CENTER,
        text_size=20,
        on_submit=lambda e: check_answer(),
        expand=True,
    )
    feedback_icon = ft.Icon(icon=ft.Icons.INFO_OUTLINE, color=ft.Colors.OUTLINE, size=28)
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

    def mode_title():
        if session.mode == "intro":
            return "Раунд 0: знакомство (перепиши слова)"
        if session.mode == "review_learned":
            return "Повторение выученных слов"
        return "Основной диктант"

    def refresh_training(autoplay=False):
        w = session.current_word()
        st = session.stats()
        mode_label.value = mode_title()

        if not deck.words:
            prompt_label.value = "Список пуст"
            prompt_word.value = "Добавьте слова во вкладке «Слова»"
            answer_hint.value = ""
            answer_field.disabled = True
            check_btn.disabled = True
            skip_btn.disabled = True
            reveal_btn.disabled = True
            speak_btn.disabled = True
            feedback_icon.icon = ft.Icons.INFO_OUTLINE
            feedback_icon.color = ft.Colors.OUTLINE
            feedback_text.value = "Добавьте слова во вкладке «Слова»."
            feedback_panel.bgcolor = ft.Colors.with_opacity(0.06, ft.Colors.ON_SURFACE)
        elif w is None:
            if session.mode == "review_learned" and not session.learned_words():
                prompt_label.value = "Пока нет выученных слов"
                prompt_word.value = "Сначала выучи слова в основном режиме"
                answer_hint.value = ""
                feedback_text.value = "Слово попадёт сюда после нескольких правильных ответов подряд."
            elif st["complete"]:
                prompt_label.value = "Цель достигнута"
                prompt_word.value = "Отлично!"
                answer_hint.value = "Можно повторить выученные слова или добавить новые."
                feedback_icon.icon = ft.Icons.CELEBRATION
                feedback_icon.color = ft.Colors.GREEN
                feedback_text.value = (
                    f"Стабильно выучено {st['stable']} из {st['total']} ({st['progress_pct']}%). "
                    f"Выученные слова можно повторять в отдельной вкладке."
                )
                feedback_panel.bgcolor = ft.Colors.with_opacity(0.12, ft.Colors.GREEN)
            else:
                session.ensure_round()
                w = session.current_word()
                if w is None:
                    prompt_label.value = "Нет слов для тренировки"
                    prompt_word.value = "Добавьте слова или начни повторение"
                    answer_hint.value = ""
            answer_field.disabled = w is None
            check_btn.disabled = w is None
            skip_btn.disabled = w is None
            reveal_btn.disabled = w is None
            speak_btn.disabled = w is None

        if w is not None:
            answer_field.disabled = False
            check_btn.disabled = False
            skip_btn.disabled = False
            reveal_btn.disabled = False
            speak_btn.disabled = False
            if session.mode == "intro":
                prompt_label.value = f"Знакомство: посмотри и перепиши слово на {deck.lang_term.lower()}"
                prompt_word.value = w.translation
                answer_hint.value = f"Немецкий: {w.term}"
                if not feedback_text.value or feedback_text.value.startswith("Введите ответ"):
                    feedback_icon.icon = ft.Icons.HEARING
                    feedback_icon.color = ft.Colors.BLUE
                    feedback_text.value = "Слушай русское и немецкое слово, затем перепиши немецкий вариант."
                    feedback_panel.bgcolor = ft.Colors.with_opacity(0.08, ft.Colors.BLUE)
            elif session.mode == "review_learned":
                prompt_label.value = f"Повторение выученных: переведи на {deck.lang_term.lower()}"
                prompt_word.value = w.translation
                answer_hint.value = ""
            else:
                prompt_label.value = f"Переведи на {deck.lang_term.lower()}:"
                prompt_word.value = w.translation
                answer_hint.value = ""

        total_r = st["round_total"]
        pos_r = max(0, st["round_pos"] - 1) if st["round_pos"] else 0
        round_progress.value = (pos_r / total_r) if total_r else 0
        round_info.value = (
            f"{mode_title()} • слово {min(st['round_pos'] if st['round_pos'] else (1 if total_r else 0), total_r)} из {total_r}"
            if total_r else f"{mode_title()}"
        )
        stats_row.value = (
            f"Всего: {st['total']} • стабильно: {st['stable']} ({st['progress_pct']}%) • "
            f"учим: {st['learning']} • цель: {st['target_pct']}%"
        )
        page.update()
        if autoplay and w is not None:
            speak_current_word(auto=True)

    def build_diff_hint(given: str, expected: str) -> str:
        if not given:
            return ""
        marks = []
        maxlen = max(len(given), len(expected))
        for i in range(maxlen):
            g = given[i] if i < len(given) else ""
            e = expected[i] if i < len(expected) else ""
            marks.append("В·" if g == e else "^")
        hint = "".join(marks)
        if "^" in hint:
            return f"\nПодсказка (позиционно): {hint}"
        return ""

    def show_result(res: dict):
        expected = res["expected"]
        given = (res.get("given") or "").strip()
        translation = res.get("translation", "")
        if res.get("correct"):
            feedback_icon.icon = ft.Icons.CHECK_CIRCLE
            feedback_icon.color = ft.Colors.GREEN
            extra = " (переписано!)" if res.get("mode") == "intro" else ""
            feedback_text.value = f"Верно!  {translation} → {expected}{extra}"
            feedback_panel.bgcolor = ft.Colors.with_opacity(0.12, ft.Colors.GREEN)
        else:
            diff = build_diff_hint(given, expected)
            if res.get("minor"):
                feedback_icon.icon = ft.Icons.ERROR_OUTLINE
                feedback_icon.color = ft.Colors.ORANGE
                feedback_text.value = (
                    f"Почти! Мелкая ошибка.\n"
                    f"Русский: {translation}\n"
                    f"Правильно: {expected}\n"
                    f"Ты ввёл: {given if given else '—'}{diff}\n"
                    f"Слово вернётся через 1-2 слова."
                )
                feedback_panel.bgcolor = ft.Colors.with_opacity(0.10, ft.Colors.ORANGE)
            else:
                feedback_icon.icon = ft.Icons.CANCEL
                feedback_icon.color = ft.Colors.RED
                feedback_text.value = (
                    f"Неверно.\n"
                    f"Русский: {translation}\n"
                    f"Правильно: {expected}\n"
                    f"Ты ввёл: {given if given else '—'}{diff}"
                )
                feedback_panel.bgcolor = ft.Colors.with_opacity(0.10, ft.Colors.RED)
            speak(expected, "de")
        page.update()


    def check_answer(e=None):
        if not session.current_word():
            return
        ans = answer_field.value or ""
        res = session.submit_answer(ans)
        if res.get("ok"):
            persist()
            show_result(res)
            answer_field.value = ""
            # On mistakes we already play the correct German answer; don't override it.
            refresh_training(autoplay=bool(res.get("correct")))
            answer_field.focus()
            refresh_words_list()
            refresh_learned_list()
            refresh_stats()
        page.update()

    def skip_word(e=None):
        if not session.current_word():
            return
        res = session.submit_answer("")
        if res.get("ok"):
            persist()
            show_result(res)
            answer_field.value = ""
            refresh_training(autoplay=False)
            answer_field.focus()
            refresh_words_list()
            refresh_learned_list()
            refresh_stats()

    def reveal_answer(e=None):
        w = session.current_word()
        if not w:
            return
        feedback_icon.icon = ft.Icons.VISIBILITY
        feedback_icon.color = ft.Colors.BLUE
        feedback_text.value = f"Подсказка: {w.translation}\nПравильно: {w.term}"
        feedback_panel.bgcolor = ft.Colors.with_opacity(0.10, ft.Colors.BLUE)
        answer_field.value = w.term
        speak(w.term, "de")
        answer_field.focus()
        page.update()

    def toggle_tts(e=None):
        tts_enabled["value"] = not tts_enabled["value"]
        tts_btn.icon = ft.Icons.VOLUME_UP if tts_enabled["value"] else ft.Icons.VOLUME_OFF
        tts_btn.tooltip = "Озвучка: вкл" if tts_enabled["value"] else "Озвучка: выкл"
        if not tts_enabled["value"]:
            stop_audio()
        page.update()

    check_btn = ft.FilledButton("Проверить", icon=ft.Icons.CHECK, on_click=check_answer)
    skip_btn = ft.TextButton("Пропустить", icon=ft.Icons.SKIP_NEXT, on_click=skip_word)
    reveal_btn = ft.TextButton("Показать ответ", icon=ft.Icons.VISIBILITY, on_click=reveal_answer)
    speak_btn = ft.OutlinedButton("Произнести", icon=ft.Icons.VOLUME_UP, on_click=lambda e: speak_current_word())
    tts_btn = ft.IconButton(ft.Icons.VOLUME_UP, tooltip="Озвучка: вкл", on_click=toggle_tts)

    training_view = ft.Container(
        content=ft.Column(
            [
                ft.Row([
                    ft.Text("Режим тренировки", size=22, weight=ft.FontWeight.BOLD, expand=True),
                    tts_btn,
                ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
                mode_label,
                round_info,
                round_progress,
                stats_row,
                ft.Container(height=6),
                ft.Container(
                    content=ft.Column(
                        [prompt_label, prompt_word, answer_hint],
                        horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                        spacing=6,
                    ),
                    alignment=ft.Alignment.CENTER,
                    padding=20,
                    border_radius=16,
                    bgcolor=ft.Colors.with_opacity(0.05, ft.Colors.PRIMARY),
                ),
                ft.Container(height=4),
                ft.Row([answer_field], alignment=ft.MainAxisAlignment.CENTER),
                umlaut_row,
                ft.Row([check_btn, speak_btn, skip_btn, reveal_btn], alignment=ft.MainAxisAlignment.CENTER, wrap=True, spacing=8),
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
        label="Добавить словами (каждая строка: слово - перевод)",
        multiline=True,
        min_lines=5,
        max_lines=10,
        hint_text="der Hund - собака\ndie Katze - кошка\nApfel; яблоко",
    )

    words_list = ft.Column(spacing=4, scroll=ft.ScrollMode.AUTO, height=260)

    def refresh_words_list():
        words_list.controls.clear()
        if not deck.words:
            words_list.controls.append(ft.Text("Список пуст. Добавьте слова ниже.", color=ft.Colors.ON_SURFACE_VARIANT))
        else:
            for w in deck.words[:300]:
                status = "выучено" if is_stable(w) else f"вес {w.weight}"
                badge = ft.Container(
                    ft.Text(status, size=11),
                    padding=ft.Padding.symmetric(horizontal=8, vertical=2),
                    border_radius=10,
                    bgcolor=ft.Colors.with_opacity(0.12, ft.Colors.GREEN if is_stable(w) else ft.Colors.AMBER),
                )

                def make_delete(word_id):
                    def _del(e):
                        deck.words = [x for x in deck.words if x.id != word_id]
                        session.queue = []
                        session.current_id = None
                        session.ensure_round()
                        persist()
                        refresh_words_list()
                        refresh_learned_list()
                        refresh_training()
                        refresh_stats()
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
                        padding=ft.Padding.symmetric(horizontal=8, vertical=2),
                        border_radius=8,
                    )
                )
            if len(deck.words) > 300:
                words_list.controls.append(ft.Text(f"... и ещё {len(deck.words)-300} слов", italic=True))
        page.update()

    def save_deck_meta(e=None):
        deck.name = (deck_name_field.value or "Мой словарь").strip() or "Мой словарь"
        deck.lang_term = (lang_term_field.value or "Немецкий").strip()
        deck.lang_translation = (lang_trans_field.value or "Русский").strip()
        answer_field.label = f"Введите перевод ({deck.lang_term.lower()})"
        persist()
        refresh_training()
        refresh_learned_list()
        snack("Настройки набора сохранены", ft.Colors.GREEN)

    def add_bulk(e=None):
        text = bulk_field.value or ""
        pairs = parse_bulk_text(text)
        if not pairs:
            snack("Не найдено ни одной пары. Формат: слово - перевод", ft.Colors.RED)
            return
        added = merge_into_deck(deck, text)
        # New words were added: if intro already done, keep it; if deck was empty before, ensure intro.
        if added > 0 and len(deck.words) == added:
            deck.intro_done = False
            session.mode = "intro"
        session.queue = []
        session.current_id = None
        session.ensure_round()
        persist()
        bulk_field.value = ""
        refresh_words_list()
        refresh_learned_list()
        refresh_training(autoplay=False)
        refresh_stats()
        snack(f"Добавлено: {added} (всего в наборе: {len(deck.words)})", ft.Colors.GREEN)

    def clear_all_words(e=None):
        def confirm_delete(ev):
            deck.words.clear()
            deck.intro_done = False
            session.reset_progress()
            persist()
            refresh_words_list()
            refresh_learned_list()
            refresh_training()
            refresh_stats()
            page.pop_dialog()
            snack("Список очищен")

        def cancel(ev):
            page.pop_dialog()

        dlg = ft.AlertDialog(
            title=ft.Text("Удалить весь список?"),
            content=ft.Text("Все слова и прогресс будут удалены. Это действие нельзя отменить."),
            actions=[ft.TextButton("Отмена", on_click=cancel), ft.FilledButton("Удалить", on_click=confirm_delete, bgcolor=ft.Colors.RED)],
        )
        page.show_dialog(dlg)

    def reset_progress(e=None):
        session.reset_progress()
        persist()
        refresh_words_list()
        refresh_learned_list()
        refresh_training(autoplay=True)
        refresh_stats()
        snack("Прогресс сброшен. Начнём с раунда знакомства.", ft.Colors.BLUE)

    words_view = ft.Container(
        content=ft.Column(
            [
                ft.Text("Слова и набор", size=22, weight=ft.FontWeight.BOLD),
                deck_name_field,
                ft.Row([lang_term_field, lang_trans_field], wrap=True),
                ft.Row([ft.FilledTonalButton("Сохранить настройки набора", icon=ft.Icons.SAVE, on_click=save_deck_meta)], wrap=True),
                ft.Divider(),
                ft.Text("Добавить слова", size=16, weight=ft.FontWeight.W_600),
                ft.Text("Разделители:  -  —  ;  :  =  или табуляция. Одна пара на строке.", size=12, color=ft.Colors.ON_SURFACE_VARIANT),
                bulk_field,
                ft.Row([
                    ft.FilledButton("Добавить в набор", icon=ft.Icons.ADD, on_click=add_bulk),
                    ft.OutlinedButton("Сбросить прогресс", icon=ft.Icons.REFRESH, on_click=reset_progress),
                    ft.OutlinedButton("Очистить список", icon=ft.Icons.DELETE_FOREVER, on_click=clear_all_words),
                ], wrap=True, spacing=8),
                ft.Divider(),
                ft.Text("Слова в наборе", size=16, weight=ft.FontWeight.W_600),
                words_list,
            ],
            spacing=10,
            scroll=ft.ScrollMode.AUTO,
            expand=True,
        ),
        padding=20,
        expand=True,
    )


    # ---- LEARNED TAB ----
    learned_info = ft.Text("", size=13, color=ft.Colors.ON_SURFACE_VARIANT)
    learned_list = ft.Column(spacing=4, scroll=ft.ScrollMode.AUTO)

    def start_learned_review(e=None):
        if not session.learned_words():
            snack("Пока нет выученных слов для повторения", ft.Colors.AMBER)
            return
        session.start_learned_review()
        nav.selected_index = 0
        body.content = training_view
        refresh_training(autoplay=True)
        page.update()
        snack("Запущен диктант по выученным словам", ft.Colors.GREEN)

    def back_to_main_mode(e=None):
        session.mode = "main"
        session.queue = []
        session.current_id = None
        session.ensure_round()
        nav.selected_index = 0
        body.content = training_view
        refresh_training(autoplay=True)
        page.update()

    def refresh_learned_list():
        learned = session.learned_words()
        learned_info.value = f"Выучено/стабильно: {len(learned)} из {len(deck.words)}. Эти слова можно периодически повторять."
        learned_list.controls.clear()
        if not learned:
            learned_list.controls.append(ft.Text("Пока пусто. Слова появятся здесь после нескольких правильных ответов подряд.", color=ft.Colors.ON_SURFACE_VARIANT))
        else:
            for w in learned:
                def make_return(word_id):
                    def _ret(e):
                        session.return_to_learning(word_id)
                        persist()
                        refresh_learned_list()
                        refresh_training()
                        refresh_stats()
                        snack("Слово возвращено в активное изучение")
                    return _ret

                learned_list.controls.append(
                    ft.Container(
                        ft.Row([
                            ft.Text(w.term, weight=ft.FontWeight.W_500, expand=True, selectable=True),
                            ft.Text(w.translation, color=ft.Colors.ON_SURFACE_VARIANT, expand=True, selectable=True),
                            ft.Text(f"серия: {w.correct_streak}", size=12),
                            ft.OutlinedButton("Вернуть в изучение", icon=ft.Icons.UNDO, on_click=make_return(w.id)),
                        ], vertical_alignment=ft.CrossAxisAlignment.CENTER),
                        padding=ft.Padding.symmetric(horizontal=8, vertical=4),
                        border_radius=8,
                    )
                )
        page.update()

    learned_view = ft.Container(
        content=ft.Column(
            [
                ft.Text("Выученные (повторение)", size=22, weight=ft.FontWeight.BOLD),
                ft.Text("Слова, которые вы уже надёжно выучили (можно повторять отдельно).", size=13, color=ft.Colors.ON_SURFACE_VARIANT),
                learned_info,
                ft.Row([
                    ft.FilledButton("Запустить диктант по выученным", icon=ft.Icons.PLAY_ARROW, on_click=start_learned_review),
                    ft.OutlinedButton("Вернуться к основному режиму", icon=ft.Icons.SCHOOL, on_click=back_to_main_mode),
                ], wrap=True, spacing=8),
                ft.Divider(),
                learned_list,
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
        label="Код набора (для передачи между устройствами)",
        multiline=True,
        min_lines=4,
        max_lines=8,
        read_only=False,
        hint_text="Нажми «Сгенерировать код», скопируй и отправь себе в мессенджер",
    )
    include_progress_switch = ft.Switch(label="Включить прогресс изучения в код/файл", value=True)

    def generate_share_code(e=None):
        try:
            share_code_field.value = encode_share_code(deck, include_progress=include_progress_switch.value)
            page.update()
            snack("Код сгенерирован", ft.Colors.GREEN)
        except Exception as ex:
            snack(f"Ошибка генерации: {ex}", ft.Colors.RED)

    async def _copy_share_code_async():
        if not share_code_field.value:
            generate_share_code()
        code = share_code_field.value or ""
        await clipboard.set(code)
        snack("Код скопирован в буфер обмена", ft.Colors.GREEN)

    def copy_share_code(e=None):
        page.run_task(_copy_share_code_async)

    async def _paste_share_code_async():
        text_clip = await clipboard.get()
        if not text_clip:
            snack("Буфер обмена пуст или недоступен. Вставьте код вручную.", ft.Colors.AMBER)
            return
        share_code_field.value = text_clip
        page.update()
        snack("Вставлено из буфера обмена")

    def paste_share_code(e=None):
        page.run_task(_paste_share_code_async)

    def import_from_code(e=None):
        code = (share_code_field.value or "").strip()
        if not code:
            snack("Вставьте код набора в поле выше", ft.Colors.RED)
            return
        try:
            new_deck = decode_share_code(code)
            if not new_deck.words:
                snack("В коде не найдено слов", ft.Colors.RED)
                return
            apply_imported_deck(new_deck)
        except Exception as ex:
            snack(f"Не удалось импортировать код: {ex}", ft.Colors.RED)

    def apply_imported_deck(new_deck: Deck):
        nonlocal deck, session
        deck.name = new_deck.name or deck.name
        deck.lang_term = new_deck.lang_term or deck.lang_term
        deck.lang_translation = new_deck.lang_translation or deck.lang_translation
        deck.words = new_deck.words
        deck.version = new_deck.version
        deck.intro_done = bool(getattr(new_deck, "intro_done", False))
        session = RoundState(deck=deck)
        session.ensure_round()
        deck_name_field.value = deck.name
        lang_term_field.value = deck.lang_term
        lang_trans_field.value = deck.lang_translation
        answer_field.label = f"Введите перевод ({deck.lang_term.lower()})"
        persist()
        refresh_words_list()
        refresh_learned_list()
        refresh_training(autoplay=False)
        refresh_stats()
        snack(f"Импортирован набор: {len(deck.words)} слов", ft.Colors.GREEN)

    save_picker = ft.FilePicker()
    open_picker = ft.FilePicker()

    async def _export_to_file_async():
        default_name = (deck.name or "slovar").replace(" ", "_") + ".json"
        try:
            data = export_deck_json(deck, include_progress=include_progress_switch.value)
            path = await save_picker.save_file(
                dialog_title="\u042d\u043a\u0441\u043f\u043e\u0440\u0442 \u0441\u043b\u043e\u0432\u0430\u0440\u044f",
                file_name=default_name,
                src_bytes=data.encode("utf-8"),
            )
            if path:
                snack(f"\u0424\u0430\u0439\u043b \u0441\u043e\u0445\u0440\u0430\u043d\u0435\u043d: {path}", ft.Colors.GREEN)
        except Exception as ex:
            snack(f"\u041e\u0448\u0438\u0431\u043a\u0430 \u044d\u043a\u0441\u043f\u043e\u0440\u0442\u0430: {ex}", ft.Colors.RED)

    def export_to_file(e=None):
        page.run_task(_export_to_file_async)

    async def _import_from_file_async():
        try:
            files = await open_picker.pick_files(
                dialog_title="\u0418\u043c\u043f\u043e\u0440\u0442 \u0441\u043b\u043e\u0432\u0430\u0440\u044f",
                allowed_extensions=["json", "txt"],
                allow_multiple=False,
                with_data=True,
            )
            if not files:
                return
            f = files[0]
            content = None
            if getattr(f, "bytes", None):
                content = bytes(f.bytes).decode("utf-8")
            elif f.path:
                with open(f.path, "r", encoding="utf-8") as fh:
                    content = fh.read()
            else:
                snack("\u041d\u0435 \u0443\u0434\u0430\u043b\u043e\u0441\u044c \u043f\u0440\u043e\u0447\u0438\u0442\u0430\u0442\u044c \u0444\u0430\u0439\u043b. \u0412\u044b\u0431\u0435\u0440\u0438\u0442\u0435 \u0444\u0430\u0439\u043b \u0441 \u0440\u0430\u0441\u0448\u0438\u0440\u0435\u043d\u0438\u0435\u043c .json \u0438\u043b\u0438 .txt.", ft.Colors.AMBER)
                return
            new_deck = import_deck_json(content)
            apply_imported_deck(new_deck)
        except Exception as ex:
            snack(f"\u041e\u0448\u0438\u0431\u043a\u0430 \u0438\u043c\u043f\u043e\u0440\u0442\u0430: {ex}", ft.Colors.RED)

    def import_from_file(e=None):
        page.run_task(_import_from_file_async)

    async def _copy_plain_text_async():
        txt = deck_to_plain_text(deck)
        await clipboard.set(txt)
        snack("\u0421\u043b\u043e\u0432\u0430\u0440\u044c \u0441\u043a\u043e\u043f\u0438\u0440\u043e\u0432\u0430\u043d \u043a\u0430\u043a \u0442\u0435\u043a\u0441\u0442", ft.Colors.GREEN)

    def copy_plain_text(e=None):
        page.run_task(_copy_plain_text_async)

    sync_view = ft.Container(
        content=ft.Column(
            [
                ft.Text("Обмен между устройствами", size=22, weight=ft.FontWeight.BOLD),
                ft.Text(
                    "Самый простой способ: сгенерировать код, скопировать его и отправить себе в Telegram/мессенджер. "
                    "На другом устройстве вставьте код и нажмите «Импортировать».",
                    size=13, color=ft.Colors.ON_SURFACE_VARIANT,
                ),
                include_progress_switch,
                ft.Row([
                    ft.FilledButton("Сгенерировать код", icon=ft.Icons.QR_CODE_2, on_click=generate_share_code),
                    ft.OutlinedButton("Скопировать код", icon=ft.Icons.COPY, on_click=copy_share_code),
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
                    ft.OutlinedButton("Скопировать как текст", icon=ft.Icons.TEXT_SNIPPET, on_click=copy_plain_text),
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
            f"Цель курса: {st['target_pct']}% слов по {st['stable_streak']} верных подряд\n"
            f"Текущий режим: {mode_title()}\n"
            f"Текущий раунд: {st['round']}"
        )
        hard_words_column.controls.clear()
        hard = st["hard"]
        if not hard:
            hard_words_column.controls.append(ft.Text("Сложных слов пока нет — отличный прогресс!", color=ft.Colors.GREEN))
        else:
            hard_words_column.controls.append(ft.Text("Слова, которые чаще всего вызывают ошибки:", weight=ft.FontWeight.W_600))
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
                ft.Text("Как работает интервальное повторение", size=16, weight=ft.FontWeight.W_600),
                ft.Text(
                    "• Раунд 0 (знакомство): показываются русский и немецкий вариант, звучит озвучка и нужно переписать слово.\n"
                    "• Основной диктант: показывается русский вариант и озвучивается; вы вводите перевод.\n"
                    "• Мелкая ошибка (опечатка 1-2 буквы, артикль, одно слово в фразе): слово вернётся через 1-2 слова.\n"
                    "• Грубая ошибка: вес слова растёт, оно чаще появляется в следующих раундах.\n"
                    "• Слово становится выученным после серии правильных ответов подряд, но остаётся для ручного повторения.\n"
                    "• Цель курса: довести 90% слов до стабильного состояния.",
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
            refresh_training(autoplay=False)
        elif idx == 1:
            refresh_words_list()
        elif idx == 2:
            refresh_learned_list()
        elif idx == 3:
            pass
        elif idx == 4:
            refresh_stats()
        page.update()

    def toggle_theme(e):
        page.theme_mode = ft.ThemeMode.DARK if page.theme_mode in (ft.ThemeMode.LIGHT, ft.ThemeMode.SYSTEM) else ft.ThemeMode.LIGHT
        theme_btn.icon = ft.Icons.DARK_MODE if page.theme_mode == ft.ThemeMode.LIGHT else ft.Icons.LIGHT_MODE
        page.update()

    theme_btn = ft.IconButton(ft.Icons.DARK_MODE, tooltip="Переключить тему", on_click=toggle_theme)

    views = [training_view, words_view, learned_view, sync_view, stats_view]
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
                "Диктант слов с интервальным повторением.\n\n"
                "• Раунд 0: знакомство и переписка (RU + DE).\n"
                "• Диктант: русский показ/озвучка + ввод немецкого.\n"
                "• Мелкие ошибки возвращаются через 1-2 слова.\n"
                "• Выученные слова можно отдельно повторять.\n\n"
                "Vibe Coding проект (сделано с помощью AI / OpenCode).",
                size=13,
            ),
            actions=[ft.TextButton("Закрыть", on_click=lambda e: close_dlg())],
        )
        def close_dlg():
            page.pop_dialog()
        page.show_dialog(dlg)

    nav = ft.NavigationBar(
        selected_index=0,
        on_change=on_nav_change,
        destinations=[
            ft.NavigationBarDestination(icon=ft.Icons.SCHOOL_OUTLINED, selected_icon=ft.Icons.SCHOOL, label="Тренировка"),
            ft.NavigationBarDestination(icon=ft.Icons.LIST_ALT_OUTLINED, selected_icon=ft.Icons.LIST_ALT, label="Слова"),
            ft.NavigationBarDestination(icon=ft.Icons.TASK_ALT_OUTLINED, selected_icon=ft.Icons.TASK_ALT, label="Выученные"),
            ft.NavigationBarDestination(icon=ft.Icons.SYNC_ALT_OUTLINED, selected_icon=ft.Icons.SYNC_ALT, label="Обмен"),
            ft.NavigationBarDestination(icon=ft.Icons.INSIGHTS_OUTLINED, selected_icon=ft.Icons.INSIGHTS, label="Статистика"),
        ],
    )

    page.navigation_bar = nav
    page.add(body)
    refresh_training(autoplay=True)
    refresh_words_list()
    refresh_learned_list()
    refresh_stats()


if __name__ == "__main__":
    ft.run(main)

