import asyncio
import flet as ft
from core import (
    Deck, WordEntry, RoundState,
    merge_into_deck, parse_bulk_text, export_deck_json, import_deck_json,
    encode_share_code, decode_share_code, deck_to_plain_text,
    load_deck, save_deck,
)
from core.session import is_stable, STABLE_STREAK
from core.tts import synthesize_mp3_base64


UMLAUTS = ["ä", "ö", "ü", "Ä", "Ö", "Ü", "ß"]


def main(page: ft.Page):
    page.title = "Запоминалка - диктант слов"
    page.theme_mode = ft.ThemeMode.SYSTEM
    page.padding = 0
    page.window_min_width = 420
    page.window_min_height = 720
    page.theme = ft.Theme(color_scheme_seed="indigo")
    page.dark_theme = ft.Theme(color_scheme_seed="indigo")

    deck: Deck = load_deck()
    session = RoundState(deck=deck)
    session.ensure_round()


    tts_enabled = {"value": True}
    tts_queue: list[tuple[str, str]] = []
    tts_seq = {"value": 0}

    async def _play_tts_async(text: str, lang: str, seq: int):
        if not tts_enabled["value"] or seq != tts_seq["value"]:
            return
        try:
            src_b64 = await asyncio.to_thread(synthesize_mp3_base64, text, lang)
            if not src_b64 or seq != tts_seq["value"] or not tts_enabled["value"]:
                return
            audio.src_base64 = src_b64
            audio.update()
            audio.play()
        except Exception:
            return

    def on_audio_state(e):
        try:
            state = str(getattr(e, "data", "") or "").lower()
        except Exception:
            state = ""
        if state == "completed" and tts_queue:
            nxt = tts_queue.pop(0)
            page.run_task(_play_tts_async, nxt[0], nxt[1], tts_seq["value"])

    audio = ft.Audio(autoplay=False, on_state_changed=on_audio_state)
    page.overlay.append(audio)

    def _play_tts(text: str, lang: str):
        if not tts_enabled["value"] or not text or not text.strip():
            return
        tts_seq["value"] += 1
        page.run_task(_play_tts_async, text, lang, tts_seq["value"])

    def stop_audio():
        tts_seq["value"] += 1
        tts_queue.clear()
        try:
            audio.pause()
        except Exception:
            pass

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
        page.snack_bar = ft.SnackBar(ft.Text(msg), bgcolor=color)
        page.snack_bar.open = True
        page.update()

    # ---- TRAINING TAB ----
    mode_label = ft.Text("", size=13, weight=ft.FontWeight.W_600, color=ft.colors.PRIMARY)
    prompt_label = ft.Text("", size=14, color=ft.colors.ON_SURFACE_VARIANT)
    prompt_word = ft.Text("", size=34, weight=ft.FontWeight.BOLD, selectable=True, text_align=ft.TextAlign.CENTER)
    answer_hint = ft.Text("", size=18, color=ft.colors.ON_SURFACE_VARIANT, selectable=True, text_align=ft.TextAlign.CENTER)
    answer_field = ft.TextField(
        label="Введите перевод",
        autofocus=True,
        text_align=ft.TextAlign.CENTER,
        text_size=20,
        on_submit=lambda e: check_answer(),
        expand=True,
    )
    feedback_icon = ft.Icon(name=ft.icons.INFO_OUTLINE, color=ft.colors.OUTLINE, size=28)
    feedback_text = ft.Text("Введите ответ и нажмите «Проверить».", size=15, selectable=True)
    feedback_panel = ft.Container(
        content=ft.Row([feedback_icon, ft.Container(feedback_text, expand=True)], vertical_alignment=ft.CrossAxisAlignment.START),
        padding=14,
        border_radius=12,
        bgcolor=ft.colors.with_opacity(0.06, ft.colors.ON_SURFACE),
    )

    round_progress = ft.ProgressBar(value=0, height=8, border_radius=4)
    round_info = ft.Text("", size=13, color=ft.colors.ON_SURFACE_VARIANT)
    stats_row = ft.Text("", size=13, color=ft.colors.ON_SURFACE_VARIANT)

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
            feedback_icon.name = ft.icons.INFO_OUTLINE
            feedback_icon.color = ft.colors.OUTLINE
            feedback_text.value = "Добавьте слова во вкладке «Слова»."
            feedback_panel.bgcolor = ft.colors.with_opacity(0.06, ft.colors.ON_SURFACE)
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
                feedback_icon.name = ft.icons.CELEBRATION
                feedback_icon.color = ft.colors.GREEN
                feedback_text.value = (
                    f"Стабильно выучено {st['stable']} из {st['total']} ({st['progress_pct']}%). "
                    f"Выученные слова можно повторять в отдельной вкладке."
                )
                feedback_panel.bgcolor = ft.colors.with_opacity(0.12, ft.colors.GREEN)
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
                    feedback_icon.name = ft.icons.HEARING
                    feedback_icon.color = ft.colors.BLUE
                    feedback_text.value = "Слушай русское и немецкое слово, затем перепиши немецкий вариант."
                    feedback_panel.bgcolor = ft.colors.with_opacity(0.08, ft.colors.BLUE)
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
            feedback_icon.name = ft.icons.CHECK_CIRCLE
            feedback_icon.color = ft.colors.GREEN
            extra = " (переписано!)" if res.get("mode") == "intro" else ""
            feedback_text.value = f"Верно!  {translation} → {expected}{extra}"
            feedback_panel.bgcolor = ft.colors.with_opacity(0.12, ft.colors.GREEN)
        else:
            diff = build_diff_hint(given, expected)
            if res.get("minor"):
                feedback_icon.name = ft.icons.ERROR_OUTLINE
                feedback_icon.color = ft.colors.ORANGE
                feedback_text.value = (
                    f"Почти! Мелкая ошибка.\n"
                    f"Русский: {translation}\n"
                    f"Правильно: {expected}\n"
                    f"Ты ввёл: {given if given else '—'}{diff}\n"
                    f"Слово вернётся через 1-2 слова."
                )
                feedback_panel.bgcolor = ft.colors.with_opacity(0.10, ft.colors.ORANGE)
            else:
                feedback_icon.name = ft.icons.CANCEL
                feedback_icon.color = ft.colors.RED
                feedback_text.value = (
                    f"Неверно.\n"
                    f"Русский: {translation}\n"
                    f"Правильно: {expected}\n"
                    f"Ты ввёл: {given if given else '—'}{diff}"
                )
                feedback_panel.bgcolor = ft.colors.with_opacity(0.10, ft.colors.RED)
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
        feedback_icon.name = ft.icons.VISIBILITY
        feedback_icon.color = ft.colors.BLUE
        feedback_text.value = f"Подсказка: {w.translation}\nПравильно: {w.term}"
        feedback_panel.bgcolor = ft.colors.with_opacity(0.10, ft.colors.BLUE)
        answer_field.value = w.term
        speak(w.term, "de")
        answer_field.focus()
        page.update()

    def toggle_tts(e=None):
        tts_enabled["value"] = not tts_enabled["value"]
        tts_btn.icon = ft.icons.VOLUME_UP if tts_enabled["value"] else ft.icons.VOLUME_OFF
        tts_btn.tooltip = "Озвучка: вкл" if tts_enabled["value"] else "Озвучка: выкл"
        if not tts_enabled["value"]:
            stop_audio()
        page.update()

    check_btn = ft.FilledButton("Проверить", icon=ft.icons.CHECK, on_click=check_answer)
    skip_btn = ft.TextButton("Пропустить", icon=ft.icons.SKIP_NEXT, on_click=skip_word)
    reveal_btn = ft.TextButton("Показать ответ", icon=ft.icons.VISIBILITY, on_click=reveal_answer)
    speak_btn = ft.OutlinedButton("Произнести", icon=ft.icons.VOLUME_UP, on_click=lambda e: speak_current_word())
    tts_btn = ft.IconButton(ft.icons.VOLUME_UP, tooltip="Озвучка: вкл", on_click=toggle_tts)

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
                    alignment=ft.alignment.center,
                    padding=20,
                    border_radius=16,
                    bgcolor=ft.colors.with_opacity(0.05, ft.colors.PRIMARY),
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
            words_list.controls.append(ft.Text("Список пуст. Добавьте слова ниже.", color=ft.colors.ON_SURFACE_VARIANT))
        else:
            for w in deck.words[:300]:
                status = "выучено" if is_stable(w) else f"вес {w.weight}"
                badge = ft.Container(
                    ft.Text(status, size=11),
                    padding=ft.padding.symmetric(horizontal=8, vertical=2),
                    border_radius=10,
                    bgcolor=ft.colors.with_opacity(0.12, ft.colors.GREEN if is_stable(w) else ft.colors.AMBER),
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
                                ft.Text(f"{w.translation}", color=ft.colors.ON_SURFACE_VARIANT, expand=True, selectable=True),
                                badge,
                                ft.IconButton(ft.icons.DELETE_OUTLINE, icon_color=ft.colors.RED_300, tooltip="Удалить", on_click=make_delete(w.id)),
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
        deck.lang_term = (lang_term_field.value or "Немецкий").strip()
        deck.lang_translation = (lang_trans_field.value or "Русский").strip()
        answer_field.label = f"Введите перевод ({deck.lang_term.lower()})"
        persist()
        refresh_training()
        refresh_learned_list()
        snack("Настройки набора сохранены", ft.colors.GREEN)

    def add_bulk(e=None):
        text = bulk_field.value or ""
        pairs = parse_bulk_text(text)
        if not pairs:
            snack("Не найдено ни одной пары. Формат: слово - перевод", ft.colors.RED)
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
        snack(f"Добавлено: {added} (всего в наборе: {len(deck.words)})", ft.colors.GREEN)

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
            dlg.open = False
            page.update()
            snack("Список очищен")

        def cancel(ev):
            dlg.open = False
            page.update()

        dlg = ft.AlertDialog(
            title=ft.Text("Удалить весь список?"),
            content=ft.Text("Все слова и прогресс будут удалены. Это действие нельзя отменить."),
            actions=[ft.TextButton("Отмена", on_click=cancel), ft.FilledButton("Удалить", on_click=confirm_delete, bgcolor=ft.colors.RED)],
        )
        page.dialog = dlg
        dlg.open = True
        page.update()

    def reset_progress(e=None):
        session.reset_progress()
        persist()
        refresh_words_list()
        refresh_learned_list()
        refresh_training(autoplay=True)
        refresh_stats()
        snack("Прогресс сброшен. Начнём с раунда знакомства.", ft.colors.BLUE)

    words_view = ft.Container(
        content=ft.Column(
            [
                ft.Text("Слова и набор", size=22, weight=ft.FontWeight.BOLD),
                deck_name_field,
                ft.Row([lang_term_field, lang_trans_field], wrap=True),
                ft.Row([ft.FilledTonalButton("Сохранить настройки набора", icon=ft.icons.SAVE, on_click=save_deck_meta)], wrap=True),
                ft.Divider(),
                ft.Text("Добавить слова", size=16, weight=ft.FontWeight.W_600),
                ft.Text("Разделители:  -  —  ;  :  =  или табуляция. Одна пара на строке.", size=12, color=ft.colors.ON_SURFACE_VARIANT),
                bulk_field,
                ft.Row([
                    ft.FilledButton("Добавить в набор", icon=ft.icons.ADD, on_click=add_bulk),
                    ft.OutlinedButton("Сбросить прогресс", icon=ft.icons.REFRESH, on_click=reset_progress),
                    ft.OutlinedButton("Очистить список", icon=ft.icons.DELETE_FOREVER, on_click=clear_all_words),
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
    learned_info = ft.Text("", size=13, color=ft.colors.ON_SURFACE_VARIANT)
    learned_list = ft.Column(spacing=4, scroll=ft.ScrollMode.AUTO)

    def start_learned_review(e=None):
        if not session.learned_words():
            snack("Пока нет выученных слов для повторения", ft.colors.AMBER)
            return
        session.start_learned_review()
        nav.selected_index = 0
        body.content = training_view
        refresh_training(autoplay=True)
        page.update()
        snack("Запущен диктант по выученным словам", ft.colors.GREEN)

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
            learned_list.controls.append(ft.Text("Пока пусто. Слова появятся здесь после нескольких правильных ответов подряд.", color=ft.colors.ON_SURFACE_VARIANT))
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
                            ft.Text(w.translation, color=ft.colors.ON_SURFACE_VARIANT, expand=True, selectable=True),
                            ft.Text(f"серия: {w.correct_streak}", size=12),
                            ft.OutlinedButton("Вернуть в изучение", icon=ft.icons.UNDO, on_click=make_return(w.id)),
                        ], vertical_alignment=ft.CrossAxisAlignment.CENTER),
                        padding=ft.padding.symmetric(horizontal=8, vertical=4),
                        border_radius=8,
                    )
                )
        page.update()

    learned_view = ft.Container(
        content=ft.Column(
            [
                ft.Text("Выученные (повторение)", size=22, weight=ft.FontWeight.BOLD),
                ft.Text("Слова, которые вы уже надёжно выучили (можно повторять отдельно).", size=13, color=ft.colors.ON_SURFACE_VARIANT),
                learned_info,
                ft.Row([
                    ft.FilledButton("Запустить диктант по выученным", icon=ft.icons.PLAY_ARROW, on_click=start_learned_review),
                    ft.OutlinedButton("Вернуться к основному режиму", icon=ft.icons.SCHOOL, on_click=back_to_main_mode),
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
            snack("Код сгенерирован", ft.colors.GREEN)
        except Exception as ex:
            snack(f"Ошибка генерации: {ex}", ft.colors.RED)

    async def _copy_share_code_async():
        if not share_code_field.value:
            generate_share_code()
        code = share_code_field.value or ""
        try:
            await page.set_clipboard_async(code)
        except Exception:
            page.set_clipboard(code)
        snack("Код скопирован в буфер обмена", ft.colors.GREEN)

    def copy_share_code(e=None):
        page.run_task(_copy_share_code_async)

    async def _paste_share_code_async():
        text_clip = None
        try:
            text_clip = await page.get_clipboard_async()
        except Exception:
            try:
                text_clip = page.get_clipboard()
            except Exception:
                text_clip = None
        if not text_clip:
            snack("Буфер обмена пуст или недоступен. Вставьте код вручную.", ft.colors.AMBER)
            return
        share_code_field.value = text_clip
        page.update()
        snack("Вставлено из буфера обмена")

    def paste_share_code(e=None):
        page.run_task(_paste_share_code_async)

    def import_from_code(e=None):
        code = (share_code_field.value or "").strip()
        if not code:
            snack("Вставьте код набора в поле выше", ft.colors.RED)
            return
        try:
            new_deck = decode_share_code(code)
            if not new_deck.words:
                snack("В коде не найдено слов", ft.colors.RED)
                return
            apply_imported_deck(new_deck)
        except Exception as ex:
            snack(f"Не удалось импортировать код: {ex}", ft.colors.RED)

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
        snack(f"Импортирован набор: {len(deck.words)} слов", ft.colors.GREEN)

    def on_save_file_result(e: ft.FilePickerResultEvent):
        if not e.path:
            return
        path = e.path
        try:
            data = export_deck_json(deck, include_progress=include_progress_switch.value)
            if not (path.lower().endswith(".json") or path.lower().endswith(".txt")):
                path = path + ".json"
            with open(path, "w", encoding="utf-8") as f:
                f.write(data)
            snack(f"Файл сохранён: {path}", ft.colors.GREEN)
        except Exception as ex:
            snack(f"Ошибка сохранения: {ex}", ft.colors.RED)

    def on_open_file_result(e: ft.FilePickerResultEvent):
        if not e.files:
            return
        f = e.files[0]
        try:
            if f.path:
                with open(f.path, "r", encoding="utf-8") as fh:
                    content = fh.read()
            else:
                snack("Не удалось прочитать файл с этого устройства. Вставьте содержимое вручную.", ft.colors.AMBER)
                return
            new_deck = import_deck_json(content)
            apply_imported_deck(new_deck)
        except Exception as ex:
            snack(f"Ошибка импорта: {ex}", ft.colors.RED)

    save_picker = ft.FilePicker(on_result=on_save_file_result)
    open_picker = ft.FilePicker(on_result=on_open_file_result)
    page.overlay.extend([save_picker, open_picker])

    async def _export_to_file_async():
        default_name = (deck.name or "slovar").replace(" ", "_") + ".json"
        try:
            res = save_picker.save_file(dialog_title="Экспорт словаря", file_name=default_name, allowed_extensions=["json", "txt"])
            if hasattr(res, "__await__"):
                await res
        except Exception as ex:
            snack(f"Не удалось открыть диалог сохранения: {ex}", ft.colors.RED)

    def export_to_file(e=None):
        page.run_task(_export_to_file_async)

    async def _import_from_file_async():
        try:
            res = open_picker.pick_files(dialog_title="Импорт словаря", allowed_extensions=["json", "txt"], allow_multiple=False)
            if hasattr(res, "__await__"):
                await res
        except Exception as ex:
            snack(f"Не удалось открыть диалог выбора файла: {ex}", ft.colors.RED)

    def import_from_file(e=None):
        page.run_task(_import_from_file_async)

    async def _copy_plain_text_async():
        txt = deck_to_plain_text(deck)
        try:
            await page.set_clipboard_async(txt)
        except Exception:
            page.set_clipboard(txt)
        snack("Список слов скопирован как текст", ft.colors.GREEN)

    def copy_plain_text(e=None):
        page.run_task(_copy_plain_text_async)

    sync_view = ft.Container(
        content=ft.Column(
            [
                ft.Text("Обмен между устройствами", size=22, weight=ft.FontWeight.BOLD),
                ft.Text(
                    "Самый простой способ: сгенерировать код, скопировать его и отправить себе в Telegram/мессенджер. "
                    "На другом устройстве вставьте код и нажмите «Импортировать».",
                    size=13, color=ft.colors.ON_SURFACE_VARIANT,
                ),
                include_progress_switch,
                ft.Row([
                    ft.FilledButton("Сгенерировать код", icon=ft.icons.QR_CODE_2, on_click=generate_share_code),
                    ft.OutlinedButton("Скопировать код", icon=ft.icons.COPY, on_click=copy_share_code),
                    ft.OutlinedButton("Вставить из буфера", icon=ft.icons.CONTENT_PASTE, on_click=paste_share_code),
                ], wrap=True, spacing=8),
                share_code_field,
                ft.Row([
                    ft.FilledTonalButton("Импортировать из кода", icon=ft.icons.DOWNLOAD, on_click=import_from_code),
                ], wrap=True),
                ft.Divider(),
                ft.Text("Файл (JSON)", size=16, weight=ft.FontWeight.W_600),
                ft.Text("Удобно для резервной копии или передачи файлом.", size=13, color=ft.colors.ON_SURFACE_VARIANT),
                ft.Row([
                    ft.FilledButton("Экспорт в файл", icon=ft.icons.SAVE_ALT, on_click=export_to_file),
                    ft.OutlinedButton("Импорт из файла", icon=ft.icons.FILE_OPEN, on_click=import_from_file),
                    ft.OutlinedButton("Скопировать как текст", icon=ft.icons.TEXT_SNIPPET, on_click=copy_plain_text),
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
            hard_words_column.controls.append(ft.Text("Сложных слов пока нет — отличный прогресс!", color=ft.colors.GREEN))
        else:
            hard_words_column.controls.append(ft.Text("Слова, которые чаще всего вызывают ошибки:", weight=ft.FontWeight.W_600))
            for w in hard:
                hard_words_column.controls.append(
                    ft.Row([
                        ft.Text(w.term, expand=True, weight=ft.FontWeight.W_500),
                        ft.Text(w.translation, expand=True, color=ft.colors.ON_SURFACE_VARIANT),
                        ft.Text(f"серия: {w.correct_streak}/{st['stable_streak']}", size=12),
                        ft.Text(f"ошибок: {w.total_wrong}", size=12, color=ft.colors.RED_300),
                        ft.Text(f"вес: {w.weight}", size=12),
                    ])
                )
        page.update()

    stats_view = ft.Container(
        content=ft.Column(
            [
                ft.Text("Статистика", size=22, weight=ft.FontWeight.BOLD),
                ft.Container(stats_summary, padding=12, border_radius=12, bgcolor=ft.colors.with_opacity(0.05, ft.colors.PRIMARY)),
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
                    color=ft.colors.ON_SURFACE_VARIANT,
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
        theme_btn.icon = ft.icons.DARK_MODE if page.theme_mode == ft.ThemeMode.LIGHT else ft.icons.LIGHT_MODE
        page.update()

    theme_btn = ft.IconButton(ft.icons.DARK_MODE, tooltip="Переключить тему", on_click=toggle_theme)

    views = [training_view, words_view, learned_view, sync_view, stats_view]
    body = ft.Container(content=training_view, expand=True)

    page.appbar = ft.AppBar(
        title=ft.Text("Запоминалка"),
        center_title=False,
        bgcolor=ft.colors.SURFACE_CONTAINER_HIGHEST,
        actions=[
            theme_btn,
            ft.IconButton(ft.icons.INFO_OUTLINE, tooltip="О приложении", on_click=lambda e: show_about()),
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
            dlg.open = False
            page.update()
        page.dialog = dlg
        dlg.open = True
        page.update()

    nav = ft.NavigationBar(
        selected_index=0,
        on_change=on_nav_change,
        destinations=[
            ft.NavigationBarDestination(icon=ft.icons.SCHOOL_OUTLINED, selected_icon=ft.icons.SCHOOL, label="Тренировка"),
            ft.NavigationBarDestination(icon=ft.icons.LIST_ALT_OUTLINED, selected_icon=ft.icons.LIST_ALT, label="Слова"),
            ft.NavigationBarDestination(icon=ft.icons.TASK_ALT_OUTLINED, selected_icon=ft.icons.TASK_ALT, label="Выученные"),
            ft.NavigationBarDestination(icon=ft.icons.SYNC_ALT_OUTLINED, selected_icon=ft.icons.SYNC_ALT, label="Обмен"),
            ft.NavigationBarDestination(icon=ft.icons.INSIGHTS_OUTLINED, selected_icon=ft.icons.INSIGHTS, label="Статистика"),
        ],
    )

    page.navigation_bar = nav
    page.add(body)
    refresh_training(autoplay=True)
    refresh_words_list()
    refresh_learned_list()
    refresh_stats()


if __name__ == "__main__":
    ft.app(target=main)

