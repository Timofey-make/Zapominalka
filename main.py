import flet as ft
import urllib.parse
from core import (
    Deck, WordEntry, RoundState,
    merge_into_deck, parse_bulk_text, export_deck_json, import_deck_json,
    encode_share_code, decode_share_code, deck_to_plain_text,
    load_deck, save_deck,
)
from core.session import is_stable, STABLE_STREAK


UMLAUTS = ["Г¤", "Г¶", "Гј", "Г„", "Г–", "Гњ", "Гџ"]


def tts_url(text: str, lang: str) -> str:
    # Lightweight cross-platform TTS via Google Translate endpoint.
    # Works on desktop and Android when internet is available.
    q = urllib.parse.quote(text.strip())
    return f"https://translate.google.com/translate_tts?ie=UTF-8&client=tw-ob&tl={urllib.parse.quote(lang)}&q={q}"


def main(page: ft.Page):
    page.title = "Р—Р°РїРѕРјРёРЅР°Р»РєР° - РґРёРєС‚Р°РЅС‚ СЃР»РѕРІ"
    page.theme_mode = ft.ThemeMode.SYSTEM
    page.padding = 0
    page.window_min_width = 420
    page.window_min_height = 720
    page.theme = ft.Theme(color_scheme_seed="indigo")
    page.dark_theme = ft.Theme(color_scheme_seed="indigo")

    deck: Deck = load_deck()
    session = RoundState(deck=deck)
    session.ensure_round()

    # ---- TTS ----
    tts_enabled = {"value": True}
    tts_queue: list[tuple[str, str]] = []

    def _play_tts(text: str, lang: str):
        if not tts_enabled["value"] or not text or not text.strip():
            return
        try:
            audio.src = tts_url(text, lang)
            audio.update()
            audio.play()
        except Exception:
            pass

    def on_audio_state(e):
        # Play next queued utterance (used for intro RU -> DE sequence)
        try:
            state = str(getattr(e, "data", "") or "").lower()
        except Exception:
            state = ""
        if state == "completed" and tts_queue:
            nxt = tts_queue.pop(0)
            _play_tts(nxt[0], nxt[1])

    audio = ft.Audio(src="", autoplay=False, on_state_changed=on_audio_state)
    page.overlay.append(audio)

    def stop_audio():
        tts_queue.clear()
        try:
            audio.pause()
        except Exception:
            pass

    def speak(text: str, lang: str):
        tts_queue.clear()
        _play_tts(text, lang)

    def speak_sequence(items):
        # items: [(text, lang), ...]
        tts_queue.clear()
        if not tts_enabled["value"] or not items:
            return
        first = items[0]
        rest = items[1:]
        tts_queue.extend(rest)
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
        label="Р’РІРµРґРёС‚Рµ РїРµСЂРµРІРѕРґ",
        autofocus=True,
        text_align=ft.TextAlign.CENTER,
        text_size=20,
        on_submit=lambda e: check_answer(),
        expand=True,
    )
    feedback_icon = ft.Icon(name=ft.icons.INFO_OUTLINE, color=ft.colors.OUTLINE, size=28)
    feedback_text = ft.Text("Р’РІРµРґРёС‚Рµ РѕС‚РІРµС‚ Рё РЅР°Р¶РјРёС‚Рµ В«РџСЂРѕРІРµСЂРёС‚СЊВ».", size=15, selectable=True)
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
            return "Р Р°СѓРЅРґ 0: Р·РЅР°РєРѕРјСЃС‚РІРѕ (РїРµСЂРµРїРёС€Рё СЃР»РѕРІР°)"
        if session.mode == "review_learned":
            return "РџРѕРІС‚РѕСЂРµРЅРёРµ РІС‹СѓС‡РµРЅРЅС‹С… СЃР»РѕРІ"
        return "РћСЃРЅРѕРІРЅРѕР№ РґРёРєС‚Р°РЅС‚"

    def refresh_training(autoplay=False):
        w = session.current_word()
        st = session.stats()
        mode_label.value = mode_title()

        if not deck.words:
            prompt_label.value = "РЎРїРёСЃРѕРє РїСѓСЃС‚"
            prompt_word.value = "Р”РѕР±Р°РІСЊС‚Рµ СЃР»РѕРІР° РІРѕ РІРєР»Р°РґРєРµ В«РЎР»РѕРІР°В»"
            answer_hint.value = ""
            answer_field.disabled = True
            check_btn.disabled = True
            skip_btn.disabled = True
            reveal_btn.disabled = True
            speak_btn.disabled = True
            feedback_icon.name = ft.icons.INFO_OUTLINE
            feedback_icon.color = ft.colors.OUTLINE
            feedback_text.value = "Р”РѕР±Р°РІСЊС‚Рµ СЃР»РѕРІР° РІРѕ РІРєР»Р°РґРєРµ В«РЎР»РѕРІР°В»."
            feedback_panel.bgcolor = ft.colors.with_opacity(0.06, ft.colors.ON_SURFACE)
        elif w is None:
            if session.mode == "review_learned" and not session.learned_words():
                prompt_label.value = "РџРѕРєР° РЅРµС‚ РІС‹СѓС‡РµРЅРЅС‹С… СЃР»РѕРІ"
                prompt_word.value = "РЎРЅР°С‡Р°Р»Р° РІС‹СѓС‡Рё СЃР»РѕРІР° РІ РѕСЃРЅРѕРІРЅРѕРј СЂРµР¶РёРјРµ"
                answer_hint.value = ""
                feedback_text.value = "РЎР»РѕРІРѕ РїРѕРїР°РґС‘С‚ СЃСЋРґР° РїРѕСЃР»Рµ РЅРµСЃРєРѕР»СЊРєРёС… РїСЂР°РІРёР»СЊРЅС‹С… РѕС‚РІРµС‚РѕРІ РїРѕРґСЂСЏРґ."
            elif st["complete"]:
                prompt_label.value = "Р¦РµР»СЊ РґРѕСЃС‚РёРіРЅСѓС‚Р°"
                prompt_word.value = "РћС‚Р»РёС‡РЅРѕ!"
                answer_hint.value = "РњРѕР¶РЅРѕ РїРѕРІС‚РѕСЂРёС‚СЊ РІС‹СѓС‡РµРЅРЅС‹Рµ СЃР»РѕРІР° РёР»Рё РґРѕР±Р°РІРёС‚СЊ РЅРѕРІС‹Рµ."
                feedback_icon.name = ft.icons.CELEBRATION
                feedback_icon.color = ft.colors.GREEN
                feedback_text.value = (
                    f"РЎС‚Р°Р±РёР»СЊРЅРѕ РІС‹СѓС‡РµРЅРѕ {st['stable']} РёР· {st['total']} ({st['progress_pct']}%). "
                    f"Р’С‹СѓС‡РµРЅРЅС‹Рµ СЃР»РѕРІР° РјРѕР¶РЅРѕ РїРѕРІС‚РѕСЂСЏС‚СЊ РІ РѕС‚РґРµР»СЊРЅРѕР№ РІРєР»Р°РґРєРµ."
                )
                feedback_panel.bgcolor = ft.colors.with_opacity(0.12, ft.colors.GREEN)
            else:
                session.ensure_round()
                w = session.current_word()
                if w is None:
                    prompt_label.value = "РќРµС‚ СЃР»РѕРІ РґР»СЏ С‚СЂРµРЅРёСЂРѕРІРєРё"
                    prompt_word.value = "Р”РѕР±Р°РІСЊС‚Рµ СЃР»РѕРІР° РёР»Рё РЅР°С‡РЅРё РїРѕРІС‚РѕСЂРµРЅРёРµ"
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
                prompt_label.value = f"Р—РЅР°РєРѕРјСЃС‚РІРѕ: РїРѕСЃРјРѕС‚СЂРё Рё РїРµСЂРµРїРёС€Рё СЃР»РѕРІРѕ РЅР° {deck.lang_term.lower()}"
                prompt_word.value = w.translation
                answer_hint.value = f"РќРµРјРµС†РєРёР№: {w.term}"
                if not feedback_text.value or feedback_text.value.startswith("Р’РІРµРґРёС‚Рµ РѕС‚РІРµС‚"):
                    feedback_icon.name = ft.icons.HEARING
                    feedback_icon.color = ft.colors.BLUE
                    feedback_text.value = "РЎР»СѓС€Р°Р№ СЂСѓСЃСЃРєРѕРµ Рё РЅРµРјРµС†РєРѕРµ СЃР»РѕРІРѕ, Р·Р°С‚РµРј РїРµСЂРµРїРёС€Рё РЅРµРјРµС†РєРёР№ РІР°СЂРёР°РЅС‚."
                    feedback_panel.bgcolor = ft.colors.with_opacity(0.08, ft.colors.BLUE)
            elif session.mode == "review_learned":
                prompt_label.value = f"РџРѕРІС‚РѕСЂРµРЅРёРµ РІС‹СѓС‡РµРЅРЅС‹С…: РїРµСЂРµРІРµРґРё РЅР° {deck.lang_term.lower()}"
                prompt_word.value = w.translation
                answer_hint.value = ""
            else:
                prompt_label.value = f"РџРµСЂРµРІРµРґРё РЅР° {deck.lang_term.lower()}:"
                prompt_word.value = w.translation
                answer_hint.value = ""

        total_r = st["round_total"]
        pos_r = max(0, st["round_pos"] - 1) if st["round_pos"] else 0
        round_progress.value = (pos_r / total_r) if total_r else 0
        round_info.value = (
            f"{mode_title()} вЂў СЃР»РѕРІРѕ {min(st['round_pos'] if st['round_pos'] else (1 if total_r else 0), total_r)} РёР· {total_r}"
            if total_r else f"{mode_title()}"
        )
        stats_row.value = (
            f"Р’СЃРµРіРѕ: {st['total']} вЂў СЃС‚Р°Р±РёР»СЊРЅРѕ: {st['stable']} ({st['progress_pct']}%) вЂў "
            f"СѓС‡РёРј: {st['learning']} вЂў С†РµР»СЊ: {st['target_pct']}%"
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
            return f"\nРџРѕРґСЃРєР°Р·РєР° (РїРѕР·РёС†РёРѕРЅРЅРѕ): {hint}"
        return ""

    def show_result(res: dict):
        expected = res["expected"]
        given = (res.get("given") or "").strip()
        translation = res.get("translation", "")
        if res.get("correct"):
            feedback_icon.name = ft.icons.CHECK_CIRCLE
            feedback_icon.color = ft.colors.GREEN
            extra = " (РїРµСЂРµРїРёСЃР°РЅРѕ!)" if res.get("mode") == "intro" else ""
            feedback_text.value = f"Р’РµСЂРЅРѕ!  {translation} в†’ {expected}{extra}"
            feedback_panel.bgcolor = ft.colors.with_opacity(0.12, ft.colors.GREEN)
        else:
            diff = build_diff_hint(given, expected)
            if res.get("minor"):
                feedback_icon.name = ft.icons.ERROR_OUTLINE
                feedback_icon.color = ft.colors.ORANGE
                feedback_text.value = (
                    f"РџРѕС‡С‚Рё! РњРµР»РєР°СЏ РѕС€РёР±РєР°.\n"
                    f"Р СѓСЃСЃРєРёР№: {translation}\n"
                    f"РџСЂР°РІРёР»СЊРЅРѕ: {expected}\n"
                    f"РўС‹ РІРІС‘Р»: {given if given else 'вЂ”'}{diff}\n"
                    f"РЎР»РѕРІРѕ РІРµСЂРЅС‘С‚СЃСЏ С‡РµСЂРµР· 1-2 СЃР»РѕРІР°."
                )
                feedback_panel.bgcolor = ft.colors.with_opacity(0.10, ft.colors.ORANGE)
            else:
                feedback_icon.name = ft.icons.CANCEL
                feedback_icon.color = ft.colors.RED
                feedback_text.value = (
                    f"РќРµРІРµСЂРЅРѕ.\n"
                    f"Р СѓСЃСЃРєРёР№: {translation}\n"
                    f"РџСЂР°РІРёР»СЊРЅРѕ: {expected}\n"
                    f"РўС‹ РІРІС‘Р»: {given if given else 'вЂ”'}{diff}"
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
        feedback_text.value = f"РџРѕРґСЃРєР°Р·РєР°: {w.translation}\nРџСЂР°РІРёР»СЊРЅРѕ: {w.term}"
        feedback_panel.bgcolor = ft.colors.with_opacity(0.10, ft.colors.BLUE)
        answer_field.value = w.term
        speak(w.term, "de")
        answer_field.focus()
        page.update()

    def toggle_tts(e=None):
        tts_enabled["value"] = not tts_enabled["value"]
        tts_btn.icon = ft.icons.VOLUME_UP if tts_enabled["value"] else ft.icons.VOLUME_OFF
        tts_btn.tooltip = "РћР·РІСѓС‡РєР°: РІРєР»" if tts_enabled["value"] else "РћР·РІСѓС‡РєР°: РІС‹РєР»"
        if not tts_enabled["value"]:
            stop_audio()
        page.update()

    check_btn = ft.FilledButton("РџСЂРѕРІРµСЂРёС‚СЊ", icon=ft.icons.CHECK, on_click=check_answer)
    skip_btn = ft.TextButton("РџСЂРѕРїСѓСЃС‚РёС‚СЊ", icon=ft.icons.SKIP_NEXT, on_click=skip_word)
    reveal_btn = ft.TextButton("РџРѕРєР°Р·Р°С‚СЊ РѕС‚РІРµС‚", icon=ft.icons.VISIBILITY, on_click=reveal_answer)
    speak_btn = ft.OutlinedButton("РћР·РІСѓС‡РёС‚СЊ", icon=ft.icons.VOLUME_UP, on_click=lambda e: speak_current_word())
    tts_btn = ft.IconButton(ft.icons.VOLUME_UP, tooltip="РћР·РІСѓС‡РєР°: РІРєР»", on_click=toggle_tts)

    training_view = ft.Container(
        content=ft.Column(
            [
                ft.Row([
                    ft.Text("Р РµР¶РёРј РґРёРєС‚Р°РЅС‚Р°", size=22, weight=ft.FontWeight.BOLD, expand=True),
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
    deck_name_field = ft.TextField(label="РќР°Р·РІР°РЅРёРµ РЅР°Р±РѕСЂР°", value=deck.name, dense=True)
    lang_term_field = ft.TextField(label="РЇР·С‹Рє СЃР»РѕРІР° (РѕС‚РІРµС‚)", value=deck.lang_term, dense=True, width=200)
    lang_trans_field = ft.TextField(label="РЇР·С‹Рє РїРѕРґСЃРєР°Р·РєРё", value=deck.lang_translation, dense=True, width=200)

    bulk_field = ft.TextField(
        label="Р”РѕР±Р°РІРёС‚СЊ СЃР»РѕРІР°РјРё (РєР°Р¶РґР°СЏ СЃС‚СЂРѕРєР°: СЃР»РѕРІРѕ - РїРµСЂРµРІРѕРґ)",
        multiline=True,
        min_lines=5,
        max_lines=10,
        hint_text="der Hund - СЃРѕР±Р°РєР°\ndie Katze - РєРѕС€РєР°\nApfel; СЏР±Р»РѕРєРѕ",
    )

    words_list = ft.Column(spacing=4, scroll=ft.ScrollMode.AUTO, height=260)

    def refresh_words_list():
        words_list.controls.clear()
        if not deck.words:
            words_list.controls.append(ft.Text("РЎРїРёСЃРѕРє РїСѓСЃС‚. Р”РѕР±Р°РІСЊС‚Рµ СЃР»РѕРІР° РЅРёР¶Рµ.", color=ft.colors.ON_SURFACE_VARIANT))
        else:
            for w in deck.words[:300]:
                status = "РІС‹СѓС‡РµРЅРѕ" if is_stable(w) else f"РІРµСЃ {w.weight}"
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
                        snack("РЎР»РѕРІРѕ СѓРґР°Р»РµРЅРѕ")
                    return _del

                words_list.controls.append(
                    ft.Container(
                        ft.Row(
                            [
                                ft.Text(f"{w.term}", weight=ft.FontWeight.W_500, expand=True, selectable=True),
                                ft.Text(f"{w.translation}", color=ft.colors.ON_SURFACE_VARIANT, expand=True, selectable=True),
                                badge,
                                ft.IconButton(ft.icons.DELETE_OUTLINE, icon_color=ft.colors.RED_300, tooltip="РЈРґР°Р»РёС‚СЊ", on_click=make_delete(w.id)),
                            ],
                            vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        ),
                        padding=ft.padding.symmetric(horizontal=8, vertical=2),
                        border_radius=8,
                    )
                )
            if len(deck.words) > 300:
                words_list.controls.append(ft.Text(f"... Рё РµС‰С‘ {len(deck.words)-300} СЃР»РѕРІ", italic=True))
        page.update()

    def save_deck_meta(e=None):
        deck.name = (deck_name_field.value or "РњРѕР№ СЃР»РѕРІР°СЂСЊ").strip() or "РњРѕР№ СЃР»РѕРІР°СЂСЊ"
        deck.lang_term = (lang_term_field.value or "РќРµРјРµС†РєРёР№").strip()
        deck.lang_translation = (lang_trans_field.value or "Р СѓСЃСЃРєРёР№").strip()
        answer_field.label = f"Р’РІРµРґРёС‚Рµ РїРµСЂРµРІРѕРґ ({deck.lang_term.lower()})"
        persist()
        refresh_training()
        refresh_learned_list()
        snack("РќР°СЃС‚СЂРѕР№РєРё РЅР°Р±РѕСЂР° СЃРѕС…СЂР°РЅРµРЅС‹", ft.colors.GREEN)

    def add_bulk(e=None):
        text = bulk_field.value or ""
        pairs = parse_bulk_text(text)
        if not pairs:
            snack("РќРµ РЅР°Р№РґРµРЅРѕ РЅРё РѕРґРЅРѕР№ РїР°СЂС‹. Р¤РѕСЂРјР°С‚: СЃР»РѕРІРѕ - РїРµСЂРµРІРѕРґ", ft.colors.RED)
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
        snack(f"Р”РѕР±Р°РІР»РµРЅРѕ: {added} (РІСЃРµРіРѕ РІ РЅР°Р±РѕСЂРµ: {len(deck.words)})", ft.colors.GREEN)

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
            snack("РЎРїРёСЃРѕРє РѕС‡РёС‰РµРЅ")

        def cancel(ev):
            dlg.open = False
            page.update()

        dlg = ft.AlertDialog(
            title=ft.Text("РЈРґР°Р»РёС‚СЊ РІРµСЃСЊ СЃРїРёСЃРѕРє?"),
            content=ft.Text("Р’СЃРµ СЃР»РѕРІР° Рё РїСЂРѕРіСЂРµСЃСЃ Р±СѓРґСѓС‚ СѓРґР°Р»РµРЅС‹. Р­С‚Рѕ РґРµР№СЃС‚РІРёРµ РЅРµР»СЊР·СЏ РѕС‚РјРµРЅРёС‚СЊ."),
            actions=[ft.TextButton("РћС‚РјРµРЅР°", on_click=cancel), ft.FilledButton("РЈРґР°Р»РёС‚СЊ", on_click=confirm_delete, bgcolor=ft.colors.RED)],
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
        snack("РџСЂРѕРіСЂРµСЃСЃ СЃР±СЂРѕС€РµРЅ. РќР°С‡РЅС‘Рј СЃ СЂР°СѓРЅРґР° Р·РЅР°РєРѕРјСЃС‚РІР°.", ft.colors.BLUE)

    words_view = ft.Container(
        content=ft.Column(
            [
                ft.Text("РЎР»РѕРІР° Рё РЅР°Р±РѕСЂ", size=22, weight=ft.FontWeight.BOLD),
                deck_name_field,
                ft.Row([lang_term_field, lang_trans_field], wrap=True),
                ft.Row([ft.FilledTonalButton("РЎРѕС…СЂР°РЅРёС‚СЊ РЅР°СЃС‚СЂРѕР№РєРё РЅР°Р±РѕСЂР°", icon=ft.icons.SAVE, on_click=save_deck_meta)], wrap=True),
                ft.Divider(),
                ft.Text("Р”РѕР±Р°РІРёС‚СЊ СЃР»РѕРІР°", size=16, weight=ft.FontWeight.W_600),
                ft.Text("Р Р°Р·РґРµР»РёС‚РµР»Рё:  -  вЂ”  ;  :  =  РёР»Рё С‚Р°Р±СѓР»СЏС†РёСЏ. РћРґРЅР° РїР°СЂР° РЅР° СЃС‚СЂРѕРєРµ.", size=12, color=ft.colors.ON_SURFACE_VARIANT),
                bulk_field,
                ft.Row([
                    ft.FilledButton("Р”РѕР±Р°РІРёС‚СЊ РІ РЅР°Р±РѕСЂ", icon=ft.icons.ADD, on_click=add_bulk),
                    ft.OutlinedButton("РЎР±СЂРѕСЃРёС‚СЊ РїСЂРѕРіСЂРµСЃСЃ", icon=ft.icons.REFRESH, on_click=reset_progress),
                    ft.OutlinedButton("РћС‡РёСЃС‚РёС‚СЊ СЃРїРёСЃРѕРє", icon=ft.icons.DELETE_FOREVER, on_click=clear_all_words),
                ], wrap=True, spacing=8),
                ft.Divider(),
                ft.Text("РЎР»РѕРІР° РІ РЅР°Р±РѕСЂРµ", size=16, weight=ft.FontWeight.W_600),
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
            snack("РџРѕРєР° РЅРµС‚ РІС‹СѓС‡РµРЅРЅС‹С… СЃР»РѕРІ РґР»СЏ РїРѕРІС‚РѕСЂРµРЅРёСЏ", ft.colors.AMBER)
            return
        session.start_learned_review()
        nav.selected_index = 0
        body.content = training_view
        refresh_training(autoplay=True)
        page.update()
        snack("Р—Р°РїСѓС‰РµРЅ РґРёРєС‚Р°РЅС‚ РїРѕ РІС‹СѓС‡РµРЅРЅС‹Рј СЃР»РѕРІР°Рј", ft.colors.GREEN)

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
        learned_info.value = f"Р’С‹СѓС‡РµРЅРѕ/СЃС‚Р°Р±РёР»СЊРЅРѕ: {len(learned)} РёР· {len(deck.words)}. Р­С‚Рё СЃР»РѕРІР° РјРѕР¶РЅРѕ РїРµСЂРёРѕРґРёС‡РµСЃРєРё РїРѕРІС‚РѕСЂСЏС‚СЊ."
        learned_list.controls.clear()
        if not learned:
            learned_list.controls.append(ft.Text("РџРѕРєР° РїСѓСЃС‚Рѕ. РЎР»РѕРІР° РїРѕСЏРІСЏС‚СЃСЏ Р·РґРµСЃСЊ РїРѕСЃР»Рµ РЅРµСЃРєРѕР»СЊРєРёС… РїСЂР°РІРёР»СЊРЅС‹С… РѕС‚РІРµС‚РѕРІ РїРѕРґСЂСЏРґ.", color=ft.colors.ON_SURFACE_VARIANT))
        else:
            for w in learned:
                def make_return(word_id):
                    def _ret(e):
                        session.return_to_learning(word_id)
                        persist()
                        refresh_learned_list()
                        refresh_training()
                        refresh_stats()
                        snack("РЎР»РѕРІРѕ РІРѕР·РІСЂР°С‰РµРЅРѕ РІ Р°РєС‚РёРІРЅРѕРµ РёР·СѓС‡РµРЅРёРµ")
                    return _ret

                learned_list.controls.append(
                    ft.Container(
                        ft.Row([
                            ft.Text(w.term, weight=ft.FontWeight.W_500, expand=True, selectable=True),
                            ft.Text(w.translation, color=ft.colors.ON_SURFACE_VARIANT, expand=True, selectable=True),
                            ft.Text(f"СЃРµСЂРёСЏ: {w.correct_streak}", size=12),
                            ft.OutlinedButton("Р’РµСЂРЅСѓС‚СЊ РІ РёР·СѓС‡РµРЅРёРµ", icon=ft.icons.UNDO, on_click=make_return(w.id)),
                        ], vertical_alignment=ft.CrossAxisAlignment.CENTER),
                        padding=ft.padding.symmetric(horizontal=8, vertical=4),
                        border_radius=8,
                    )
                )
        page.update()

    learned_view = ft.Container(
        content=ft.Column(
            [
                ft.Text("Р’С‹СѓС‡РµРЅРЅС‹Рµ (РїРѕРІС‚РѕСЂРµРЅРёРµ)", size=22, weight=ft.FontWeight.BOLD),
                ft.Text("РЎР»РѕРІР°, РєРѕС‚РѕСЂС‹Рµ РІС‹ СѓР¶Рµ РЅР°РґС‘Р¶РЅРѕ РѕС‚РІРµС‚РёР»Рё РЅРµСЃРєРѕР»СЊРєРѕ СЂР°Р· РїРѕРґСЂСЏРґ. РС… РїРѕР»РµР·РЅРѕ РёРЅРѕРіРґР° РїРѕРІС‚РѕСЂСЏС‚СЊ.", size=13, color=ft.colors.ON_SURFACE_VARIANT),
                learned_info,
                ft.Row([
                    ft.FilledButton("Р—Р°РїСѓСЃС‚РёС‚СЊ РґРёРєС‚Р°РЅС‚ РїРѕ РІС‹СѓС‡РµРЅРЅС‹Рј", icon=ft.icons.PLAY_ARROW, on_click=start_learned_review),
                    ft.OutlinedButton("Р’РµСЂРЅСѓС‚СЊСЃСЏ Рє РѕСЃРЅРѕРІРЅРѕРјСѓ СЂРµР¶РёРјСѓ", icon=ft.icons.SCHOOL, on_click=back_to_main_mode),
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
        label="РљРѕРґ РЅР°Р±РѕСЂР° (РґР»СЏ РїРµСЂРµРґР°С‡Рё РјРµР¶РґСѓ СѓСЃС‚СЂРѕР№СЃС‚РІР°РјРё)",
        multiline=True,
        min_lines=4,
        max_lines=8,
        read_only=False,
        hint_text="РќР°Р¶РјРё В«РЎРіРµРЅРµСЂРёСЂРѕРІР°С‚СЊ РєРѕРґВ», СЃРєРѕРїРёСЂСѓР№ Рё РѕС‚РїСЂР°РІСЊ СЃРµР±Рµ РІ РјРµСЃСЃРµРЅРґР¶РµСЂ",
    )
    include_progress_switch = ft.Switch(label="Р’РєР»СЋС‡РёС‚СЊ РїСЂРѕРіСЂРµСЃСЃ РёР·СѓС‡РµРЅРёСЏ РІ РєРѕРґ/С„Р°Р№Р»", value=True)

    def generate_share_code(e=None):
        try:
            share_code_field.value = encode_share_code(deck, include_progress=include_progress_switch.value)
            page.update()
            snack("РљРѕРґ СЃРіРµРЅРµСЂРёСЂРѕРІР°РЅ", ft.colors.GREEN)
        except Exception as ex:
            snack(f"РћС€РёР±РєР° РіРµРЅРµСЂР°С†РёРё: {ex}", ft.colors.RED)

    def copy_share_code(e=None):
        if not share_code_field.value:
            generate_share_code()
        page.set_clipboard(share_code_field.value or "")
        snack("РљРѕРґ СЃРєРѕРїРёСЂРѕРІР°РЅ РІ Р±СѓС„РµСЂ РѕР±РјРµРЅР°", ft.colors.GREEN)

    async def paste_share_code(e=None):
        text = None
        try:
            text = await page.get_clipboard_async()
        except Exception:
            try:
                text = page.get_clipboard()
            except Exception:
                text = None
        if not text:
            snack("Р‘СѓС„РµСЂ РѕР±РјРµРЅР° РїСѓСЃС‚ РёР»Рё РЅРµРґРѕСЃС‚СѓРїРµРЅ. Р’СЃС‚Р°РІСЊС‚Рµ РєРѕРґ РІСЂСѓС‡РЅСѓСЋ.", ft.colors.AMBER)
            return
        share_code_field.value = text
        page.update()
        snack("Р’СЃС‚Р°РІР»РµРЅРѕ РёР· Р±СѓС„РµСЂР° РѕР±РјРµРЅР°")

    def import_from_code(e=None):
        code = (share_code_field.value or "").strip()
        if not code:
            snack("Р’СЃС‚Р°РІСЊС‚Рµ РєРѕРґ РЅР°Р±РѕСЂР° РІ РїРѕР»Рµ РІС‹С€Рµ", ft.colors.RED)
            return
        try:
            new_deck = decode_share_code(code)
            if not new_deck.words:
                snack("Р’ РєРѕРґРµ РЅРµ РЅР°Р№РґРµРЅРѕ СЃР»РѕРІ", ft.colors.RED)
                return
            apply_imported_deck(new_deck)
        except Exception as ex:
            snack(f"РќРµ СѓРґР°Р»РѕСЃСЊ РёРјРїРѕСЂС‚РёСЂРѕРІР°С‚СЊ РєРѕРґ: {ex}", ft.colors.RED)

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
        answer_field.label = f"Р’РІРµРґРёС‚Рµ РїРµСЂРµРІРѕРґ ({deck.lang_term.lower()})"
        persist()
        refresh_words_list()
        refresh_learned_list()
        refresh_training(autoplay=False)
        refresh_stats()
        snack(f"РРјРїРѕСЂС‚РёСЂРѕРІР°РЅ РЅР°Р±РѕСЂ: {len(deck.words)} СЃР»РѕРІ", ft.colors.GREEN)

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
            snack(f"Р¤Р°Р№Р» СЃРѕС…СЂР°РЅС‘РЅ: {path}", ft.colors.GREEN)
        except Exception as ex:
            snack(f"РћС€РёР±РєР° СЃРѕС…СЂР°РЅРµРЅРёСЏ: {ex}", ft.colors.RED)

    def on_open_file_result(e: ft.FilePickerResultEvent):
        if not e.files:
            return
        f = e.files[0]
        try:
            if f.path:
                with open(f.path, "r", encoding="utf-8") as fh:
                    content = fh.read()
            else:
                snack("РќРµ СѓРґР°Р»РѕСЃСЊ РїСЂРѕС‡РёС‚Р°С‚СЊ С„Р°Р№Р» РІ СЌС‚РѕРј СЂРµР¶РёРјРµ. РСЃРїРѕР»СЊР·СѓР№С‚Рµ РёРјРїРѕСЂС‚ С‡РµСЂРµР· РєРѕРґ/С„Р°Р№Р».", ft.colors.AMBER)
                return
            new_deck = import_deck_json(content)
            apply_imported_deck(new_deck)
        except Exception as ex:
            snack(f"РћС€РёР±РєР° РёРјРїРѕСЂС‚Р°: {ex}", ft.colors.RED)

    save_picker = ft.FilePicker(on_result=on_save_file_result)
    open_picker = ft.FilePicker(on_result=on_open_file_result)
    page.overlay.extend([save_picker, open_picker])

    def export_to_file(e=None):
        default_name = (deck.name or "slovar").replace(" ", "_") + ".json"
        save_picker.save_file(dialog_title="РЎРѕС…СЂР°РЅРёС‚СЊ СЃР»РѕРІР°СЂСЊ", file_name=default_name, allowed_extensions=["json", "txt"])

    def import_from_file(e=None):
        open_picker.pick_files(dialog_title="РћС‚РєСЂС‹С‚СЊ СЃР»РѕРІР°СЂСЊ", allowed_extensions=["json", "txt"], allow_multiple=False)

    def copy_plain_text(e=None):
        page.set_clipboard(deck_to_plain_text(deck))
        snack("РЎРїРёСЃРѕРє СЃР»РѕРІ СЃРєРѕРїРёСЂРѕРІР°РЅ РєР°Рє С‚РµРєСЃС‚", ft.colors.GREEN)

    sync_view = ft.Container(
        content=ft.Column(
            [
                ft.Text("РџРµСЂРµРґР°С‡Р° РјРµР¶РґСѓ СѓСЃС‚СЂРѕР№СЃС‚РІР°РјРё", size=22, weight=ft.FontWeight.BOLD),
                ft.Text(
                    "РЎР°РјС‹Р№ РїСЂРѕСЃС‚РѕР№ СЃРїРѕСЃРѕР±: СЃРіРµРЅРµСЂРёСЂРѕРІР°С‚СЊ РєРѕРґ, СЃРєРѕРїРёСЂРѕРІР°С‚СЊ РµРіРѕ Рё РѕС‚РїСЂР°РІРёС‚СЊ СЃРµР±Рµ РІ Telegram/РјРµСЃСЃРµРЅРґР¶РµСЂ. "
                    "РќР° РґСЂСѓРіРѕРј СѓСЃС‚СЂРѕР№СЃС‚РІРµ РІСЃС‚Р°РІРёС‚СЊ РєРѕРґ Рё РЅР°Р¶Р°С‚СЊ В«РРјРїРѕСЂС‚РёСЂРѕРІР°С‚СЊВ».",
                    size=13, color=ft.colors.ON_SURFACE_VARIANT,
                ),
                include_progress_switch,
                ft.Row([
                    ft.FilledButton("РЎРіРµРЅРµСЂРёСЂРѕРІР°С‚СЊ РєРѕРґ", icon=ft.icons.QR_CODE_2, on_click=generate_share_code),
                    ft.OutlinedButton("РЎРєРѕРїРёСЂРѕРІР°С‚СЊ РєРѕРґ", icon=ft.icons.COPY, on_click=copy_share_code),
                    ft.OutlinedButton("Р’СЃС‚Р°РІРёС‚СЊ РёР· Р±СѓС„РµСЂР°", icon=ft.icons.CONTENT_PASTE, on_click=paste_share_code),
                ], wrap=True, spacing=8),
                share_code_field,
                ft.Row([
                    ft.FilledTonalButton("РРјРїРѕСЂС‚РёСЂРѕРІР°С‚СЊ РёР· РєРѕРґР°", icon=ft.icons.DOWNLOAD, on_click=import_from_code),
                ], wrap=True),
                ft.Divider(),
                ft.Text("Р¤Р°Р№Р» (JSON)", size=16, weight=ft.FontWeight.W_600),
                ft.Text("РЈРґРѕР±РЅРѕ РґР»СЏ СЂРµР·РµСЂРІРЅРѕР№ РєРѕРїРёРё РёР»Рё РїРµСЂРµРґР°С‡Рё С„Р°Р№Р»РѕРј.", size=13, color=ft.colors.ON_SURFACE_VARIANT),
                ft.Row([
                    ft.FilledButton("Р­РєСЃРїРѕСЂС‚ РІ С„Р°Р№Р»", icon=ft.icons.SAVE_ALT, on_click=export_to_file),
                    ft.OutlinedButton("РРјРїРѕСЂС‚ РёР· С„Р°Р№Р»Р°", icon=ft.icons.FILE_OPEN, on_click=import_from_file),
                    ft.OutlinedButton("РЎРєРѕРїРёСЂРѕРІР°С‚СЊ РєР°Рє С‚РµРєСЃС‚", icon=ft.icons.TEXT_SNIPPET, on_click=copy_plain_text),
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
            f"РќР°Р±РѕСЂ: {deck.name}\n"
            f"Р’СЃРµРіРѕ СЃР»РѕРІ: {st['total']}\n"
            f"РЎС‚Р°Р±РёР»СЊРЅРѕ РІС‹СѓС‡РµРЅРѕ: {st['stable']} ({st['progress_pct']}%)\n"
            f"Р’ РёР·СѓС‡РµРЅРёРё: {st['learning']}\n"
            f"Р¦РµР»СЊ РєСѓСЂСЃР°: {st['target_pct']}% СЃР»РѕРІ РїРѕ {st['stable_streak']} РІРµСЂРЅС‹С… РїРѕРґСЂСЏРґ\n"
            f"РўРµРєСѓС‰РёР№ СЂРµР¶РёРј: {mode_title()}\n"
            f"РўРµРєСѓС‰РёР№ СЂР°СѓРЅРґ: {st['round']}"
        )
        hard_words_column.controls.clear()
        hard = st["hard"]
        if not hard:
            hard_words_column.controls.append(ft.Text("РЎР»РѕР¶РЅС‹С… СЃР»РѕРІ РїРѕРєР° РЅРµС‚ вЂ” РѕС‚Р»РёС‡РЅС‹Р№ РїСЂРѕРіСЂРµСЃСЃ!", color=ft.colors.GREEN))
        else:
            hard_words_column.controls.append(ft.Text("РЎР»РѕРІР°, РєРѕС‚РѕСЂС‹Рµ С‡Р°С‰Рµ РІСЃРµРіРѕ РІС‹Р·С‹РІР°СЋС‚ РѕС€РёР±РєРё:", weight=ft.FontWeight.W_600))
            for w in hard:
                hard_words_column.controls.append(
                    ft.Row([
                        ft.Text(w.term, expand=True, weight=ft.FontWeight.W_500),
                        ft.Text(w.translation, expand=True, color=ft.colors.ON_SURFACE_VARIANT),
                        ft.Text(f"СЃРµСЂРёСЏ: {w.correct_streak}/{st['stable_streak']}", size=12),
                        ft.Text(f"РѕС€РёР±РѕРє: {w.total_wrong}", size=12, color=ft.colors.RED_300),
                        ft.Text(f"РІРµСЃ: {w.weight}", size=12),
                    ])
                )
        page.update()

    stats_view = ft.Container(
        content=ft.Column(
            [
                ft.Text("РЎС‚Р°С‚РёСЃС‚РёРєР°", size=22, weight=ft.FontWeight.BOLD),
                ft.Container(stats_summary, padding=12, border_radius=12, bgcolor=ft.colors.with_opacity(0.05, ft.colors.PRIMARY)),
                ft.Divider(),
                hard_words_column,
                ft.Container(height=10),
                ft.Text("РљР°Рє СЂР°Р±РѕС‚Р°РµС‚ РёРЅС‚РµСЂРІР°Р»СЊРЅРѕРµ РїРѕРІС‚РѕСЂРµРЅРёРµ", size=16, weight=ft.FontWeight.W_600),
                ft.Text(
                    "вЂў Р Р°СѓРЅРґ 0 (Р·РЅР°РєРѕРјСЃС‚РІРѕ): РїРѕРєР°Р·С‹РІР°СЋС‚СЃСЏ СЂСѓСЃСЃРєРёР№ Рё РЅРµРјРµС†РєРёР№ РІР°СЂРёР°РЅС‚, Р·РІСѓС‡РёС‚ РѕР·РІСѓС‡РєР° Рё РЅСѓР¶РЅРѕ РїРµСЂРµРїРёСЃР°С‚СЊ СЃР»РѕРІРѕ.\n"
                    "вЂў РћСЃРЅРѕРІРЅРѕР№ РґРёРєС‚Р°РЅС‚: РїРѕРєР°Р·С‹РІР°РµС‚СЃСЏ СЂСѓСЃСЃРєРёР№ РІР°СЂРёР°РЅС‚ Рё РѕР·РІСѓС‡РёРІР°РµС‚СЃСЏ; РІС‹ РІРІРѕРґРёС‚Рµ РїРµСЂРµРІРѕРґ.\n"
                    "вЂў РњРµР»РєР°СЏ РѕС€РёР±РєР° (РѕРїРµС‡Р°С‚РєР° 1-2 Р±СѓРєРІС‹, Р°СЂС‚РёРєР»СЊ, РѕРґРЅРѕ СЃР»РѕРІРѕ РІ С„СЂР°Р·Рµ): СЃР»РѕРІРѕ РІРµСЂРЅС‘С‚СЃСЏ С‡РµСЂРµР· 1-2 СЃР»РѕРІР°.\n"
                    "вЂў Р“СЂСѓР±Р°СЏ РѕС€РёР±РєР°: РІРµСЃ СЃР»РѕРІР° СЂР°СЃС‚С‘С‚, РѕРЅРѕ С‡Р°С‰Рµ РїРѕСЏРІР»СЏРµС‚СЃСЏ РІ СЃР»РµРґСѓСЋС‰РёС… СЂР°СѓРЅРґР°С….\n"
                    "вЂў РЎР»РѕРІРѕ СЃС‚Р°РЅРѕРІРёС‚СЃСЏ РІС‹СѓС‡РµРЅРЅС‹Рј РїРѕСЃР»Рµ СЃРµСЂРёРё РїСЂР°РІРёР»СЊРЅС‹С… РѕС‚РІРµС‚РѕРІ РїРѕРґСЂСЏРґ, РЅРѕ РѕСЃС‚Р°С‘С‚СЃСЏ РґР»СЏ СЂСѓС‡РЅРѕРіРѕ РїРѕРІС‚РѕСЂРµРЅРёСЏ.\n"
                    "вЂў Р¦РµР»СЊ РєСѓСЂСЃР°: РґРѕРІРµСЃС‚Рё 90% СЃР»РѕРІ РґРѕ СЃС‚Р°Р±РёР»СЊРЅРѕРіРѕ СЃРѕСЃС‚РѕСЏРЅРёСЏ.",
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

    theme_btn = ft.IconButton(ft.icons.DARK_MODE, tooltip="РџРµСЂРµРєР»СЋС‡РёС‚СЊ С‚РµРјСѓ", on_click=toggle_theme)

    views = [training_view, words_view, learned_view, sync_view, stats_view]
    body = ft.Container(content=training_view, expand=True)

    page.appbar = ft.AppBar(
        title=ft.Text("Р—Р°РїРѕРјРёРЅР°Р»РєР°"),
        center_title=False,
        bgcolor=ft.colors.SURFACE_CONTAINER_HIGHEST,
        actions=[
            theme_btn,
            ft.IconButton(ft.icons.INFO_OUTLINE, tooltip="Рћ РїСЂРёР»РѕР¶РµРЅРёРё", on_click=lambda e: show_about()),
        ],
    )

    def show_about():
        dlg = ft.AlertDialog(
            title=ft.Text("Р—Р°РїРѕРјРёРЅР°Р»РєР°"),
            content=ft.Text(
                "Р”РёРєС‚Р°РЅС‚ СЃР»РѕРІ СЃ РёРЅС‚РµСЂРІР°Р»СЊРЅС‹Рј РїРѕРІС‚РѕСЂРµРЅРёРµРј.\n\n"
                "вЂў Р Р°СѓРЅРґ 0: Р·РЅР°РєРѕРјСЃС‚РІРѕ Рё РїРµСЂРµРїРёСЃРєР° (RU + DE).\n"
                "вЂў Р”РёРєС‚Р°РЅС‚: СЂСѓСЃСЃРєРёР№ РїРѕРєР°Р·/РѕР·РІСѓС‡РєР° + РІРІРѕРґ РЅРµРјРµС†РєРѕРіРѕ.\n"
                "вЂў РњРµР»РєРёРµ РѕС€РёР±РєРё РІРѕР·РІСЂР°С‰Р°СЋС‚СЃСЏ С‡РµСЂРµР· 1-2 СЃР»РѕРІР°.\n"
                "вЂў Р’С‹СѓС‡РµРЅРЅС‹Рµ СЃР»РѕРІР° РјРѕР¶РЅРѕ РѕС‚РґРµР»СЊРЅРѕ РїРѕРІС‚РѕСЂСЏС‚СЊ.\n\n"
                "Vibe Coding РїСЂРѕРµРєС‚ (СЃРґРµР»Р°РЅРѕ СЃ РїРѕРјРѕС‰СЊСЋ AI / OpenCode).",
                size=13,
            ),
            actions=[ft.TextButton("Р—Р°РєСЂС‹С‚СЊ", on_click=lambda e: close_dlg())],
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
            ft.NavigationBarDestination(icon=ft.icons.SCHOOL_OUTLINED, selected_icon=ft.icons.SCHOOL, label="РўСЂРµРЅРёСЂРѕРІРєР°"),
            ft.NavigationBarDestination(icon=ft.icons.LIST_ALT_OUTLINED, selected_icon=ft.icons.LIST_ALT, label="РЎР»РѕРІР°"),
            ft.NavigationBarDestination(icon=ft.icons.TASK_ALT_OUTLINED, selected_icon=ft.icons.TASK_ALT, label="Р’С‹СѓС‡РµРЅРЅС‹Рµ"),
            ft.NavigationBarDestination(icon=ft.icons.SYNC_ALT_OUTLINED, selected_icon=ft.icons.SYNC_ALT, label="РћР±РјРµРЅ"),
            ft.NavigationBarDestination(icon=ft.icons.INSIGHTS_OUTLINED, selected_icon=ft.icons.INSIGHTS, label="РЎС‚Р°С‚РёСЃС‚РёРєР°"),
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

