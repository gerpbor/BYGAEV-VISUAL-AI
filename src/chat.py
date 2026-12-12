MODES = ["Спросить ChatGPT", "Спросить Codex", "Улучшить сообщение", "Перевести сообщение",
         "Исправить ошибки", "Сократить", "Расширить", "Сгенерировать ответ", "Объяснить код"]
MODELS = ["gpt-6.1-terra", "gpt-6.2-sol"]
STYLES = ["Нейтрально", "Дружелюбно", "Официально", "Просто и понятно"]
LENGTHS = ["Кратко", "Обычно", "Подробно"]


class ChatIntegration:
    def actions(self):
        if not self.active:
            return
        if not self.get_setting("enabled", False):
            return self.note("Включите AI в настройках BYGAEV.")
        self.present(self.box("AI для черновика").set_items(MODES, lambda _, i: self.confirm(i)))

    def endpoint(self):
        host = self.get_setting("host", "").strip().lower()
        if not re.fullmatch(r"(?:[a-z0-9][a-z0-9-]{0,62}\.)+[a-z]{2,63}", host):
            self.note("Укажите домен HTTPS-шлюза без пути и https:// в настройках.")
            return None
        return host

    def unlock(self, continuation):
        host = self.endpoint()
        if not host:
            return
        if self.auth and self.auth[0] == host:
            return continuation(host)
        from android.widget import EditText
        field = EditText(CompatibilityLayer.context())
        field.setInputType(129)
        field.setSingleLine(True)
        field.setHint("Код шлюза, не ключ OpenAI")
        if hasattr(field, "setImportantForAutofill"):
            field.setImportantForAutofill(8)
        def accept(*_):
            code = str(field.getText().toString()).strip()
            field.setText("")
            if code.startswith("sk-") or not re.fullmatch("[A-Za-z0-9_-]{32,128}", code):
                return self.note("Нужен отдельный код шлюза из 32–128 символов.")
            self.auth = (host, code)
            continuation(host)
        dialog = self.box("Доступ к " + host, "Код хранится в памяти до отключения.")
        dialog.set_view(field)
        dialog.set_positive_button("Продолжить", accept)
        self.present(dialog.set_negative_button("Отмена"))

    def confirm(self, mode):
        try:
            target, original, _ = CompatibilityLayer.draft()
        except Exception:
            return self.note("Поле ввода недоступно в этом чате.")
        if not original.strip() or len(original) > 8000:
            return self.note("Введите от 1 до 8000 символов в поле сообщения.")
        get = self.get_setting
        try:
            count, cents = int(get("count", "20")), int(get("cents", "30"))
            if not (1 <= count <= 999 and 1 <= cents <= 9999):
                raise ValueError()
        except ValueError:
            return self.note("Проверьте дневные лимиты в настройках.")
        model = MODELS[get("code_model", 1) if mode in (1, 8) else get("model", 0)]
        body = dict(text=original, mode=mode, model=model, language=get("language", "Русский"),
                    style=STYLES[get("style", 0)], length=get("length", 1),
                    prompt=get("prompt", ""), count=count, cents=cents)
        def ask(host):
            info = ("Передать через " + host + " в OpenAI?\n" + model + " · " + body["language"] +
                    " · " + body["style"] + " · " + LENGTHS[body["length"]] +
                    "\nИнструкция: " + (body["prompt"] or "нет") + "\n\nТекст целиком\n" + original)
            dialog = self.box(MODES[mode], info)
            dialog.set_positive_button("Передать", lambda *_: self.start(host, body, target))
            self.present(dialog.set_negative_button("Отмена"))
        self.unlock(ask)

    def start(self, host, body=None, target=None):
        if not self.active or not self.auth or self.auth[0] != host or host != self.endpoint():
            return
        if self.job:
            return self.note("Дождитесь завершения предыдущего запроса.")
        if body and not self.get_setting("enabled", False):
            return
        job = self.job = AIProvider()
        dialog = self.box("Проверка подключения…" if body is None else "Генерация…", host)
        def stop(*_):
            if self.job is job:
                self.cancel()
                self.last = "Отменено"
        dialog.set_negative_button("Отменить", stop)
        self.present(dialog, stop)

        def finish(result, error):
            if not self.active or self.job is not job:
                return
            self.job = None
            dialog.dismiss()
            self.last = error or "Успешно"
            if error:
                if error == ErrorHandler.messages[401]:
                    self.auth = None
                return self.note(error)
            if body is None:
                return self.note("Шлюз и OpenAI ответили.\n" + result)

            def insert(*_):
                try:
                    now, text, field = CompatibilityLayer.draft()
                    if now != target or text != body["text"]:
                        return self.note("Чат или черновик изменился. Вставка отменена.")
                    field.setFieldText(result.rstrip("\r\n"), True)
                except Exception:
                    self.note("Поле ввода недоступно.")
            answer = self.box("Ответ · " + body["model"], result)
            answer.set_positive_button("Вставить", insert)
            answer.set_negative_button("Копия", lambda *_: copy_to_clipboard(result))
            answer.set_neutral_button("Ещё раз", lambda *_: self.confirm(body["mode"]))
            self.present(answer)
        threading.Thread(target=job.perform, args=(host, self.auth[1], body, finish), daemon=True).start()
