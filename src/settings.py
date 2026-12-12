PROFILE = dict(avatar_gifts=True, gift_gradient=False, wallet_label="bygaev.ton", sample_price="",
               sample_unit=0, gift_prices="{}", gift_meta="{}", native_profile=True, originals="{}", phone="12345678", star=True, gift=0, bg=0, pattern=1, serial="1", collection="[]")
DEFAULTS = dict(PROFILE, enabled=False, host="", model=0, code_model=1, language="Русский",
                style=0, length=1, prompt="", count="20", cents="30")


class SettingsManager:
    def reset(self, profile):
        def apply(*_):
            if not profile:
                self.cancel()
                self.auth = None
            self.gift_ticket = None
            self.clear_native()
            self.import_settings(PROFILE.copy() if profile else DEFAULTS.copy(), reload_settings=True)
            self.note("Локальные настройки сброшены.")
        dialog = self.box("Сбросить оформление?" if profile else "Сбросить все настройки?",
                          "Локальная витрина будет очищена.")
        dialog.set_positive_button("Сбросить", apply)
        self.present(dialog.set_negative_button("Отмена"))

    def visual_settings(self):
        return [
            Header("Мой профиль · только на устройстве"),
            Switch("native_profile", "Показывать в моём профиле", True, on_change=lambda on: None if on else run_on_ui_thread(self.clear_native),
                   subtext="После изменений заново откройте свой профиль."),
            Switch("avatar_gifts", "Подарки вокруг аватара", True, subtext="До шести свободных мест. Порядок задаётся витриной."),
            Switch("gift_gradient", "Фон коллекционного подарка", False, subtext="Использовать цвета со страницы Telegram вместо фона обычных подарков."),
            Text("Загрузить оригинал из Telegram", on_click=self.fetch_gift,
                 subtext="Выберите ниже коллекцию и номер. Сеть нужна только при загрузке."),
            Input("phone", "Номер после +888", "12345678", subtext="До восьми цифр"),
            Switch("star", "★ Premium", True),
            Selector("gift", "Модель подарка", 0, GIFTS),
            Input("serial", "Номер подарка", "1", subtext="До девяти цифр"),
            Header("Подробности подарка"),
            Input("wallet_label", "Подпись кошелька", "bygaev.ton", subtext="Только имя .ton для макета. Не вводите ключи или секретные фразы."),
            Input("sample_price", "Декоративная цена", "", subtext="Пустое поле при сохранении скрывает цену."),
            Selector("sample_unit", "Единица цены", 0, ["TON", "Звёзды"]),
            Text("Сохранить цену для выбранного номера", on_click=self.set_gift_price),
            Header("Оформление предпросмотра"),
            Selector("bg", "Фон", 0, ["Ирис", "Лагуна", "Вишня", "Сапфир", "Какао"]),
            Selector("pattern", "Узор", 1, ["Без узора", "Искры", "Ромбы", "Сердца"]),
            Text("◈  Предпросмотр", accent=True, on_click=lambda *_: self.preview()),
            Text("＋  В витрину", on_click=self.add_gift),
            Text("Управление витриной", on_click=self.manage),
            Text("Сбросить оформление", red=True, on_click=lambda *_: self.reset(True)),
            Divider("Все элементы декоративные. Данные аккаунта не меняются.")]

    def ai_settings(self):
        return [
            Header("Responses API"),
            Input("host", "Домен своего шлюза", "", subtext="Например, ai.example.org"),
            Selector("model", "Основная модель", 0, MODELS),
            Selector("code_model", "Модель для кода", 1, MODELS),
            Input("language", "Язык ответа и перевода", "Русский"),
            Selector("style", "Стиль", 0, STYLES),
            Selector("length", "Длина", 1, LENGTHS),
            Input("prompt", "Дополнительная инструкция", "", subtext="До 900 символов. Не вводите секреты."),
            Header("Дневной бюджет · UTC"),
            Input("count", "Запросов в сутки", "20"),
            Input("cents", "Расход в центах США", "30"),
            Divider("Шлюз резервирует расчётную стоимость заранее. Действует меньший из лимитов клиента и сервера."),
            Text("Проверить подключение", accent=True, on_click=lambda *_: self.unlock(self.start)),
            Text("Забыть код шлюза", on_click=self.forget)]

    def forget(self, *_):
        self.auth = None
        self.cancel()
        self.note("Код удалён из памяти плагина.")

    def create_settings(self):
        return [
            Header("BYGAEV  ·  1.0.4"),
            Text("Загрузить оригинал подарка", accent=True, on_click=self.fetch_gift),
            Text("◈  Оформление профиля", subtext="Локальный предпросмотр", create_sub_fragment=self.visual_settings),
            Text("✦  Проверить витрину", on_click=lambda *_: self.preview(True)),
            Divider(),
            Switch("enabled", "AI в меню чата", False, on_change=lambda on: None if on else self.cancel()),
            Text("Модели и подключение", create_sub_fragment=self.ai_settings),
            Divider("Только текст поля ввода и параметры запроса после подтверждения."),
            Text("Диагностика", on_click=lambda *_: self.note(self.report())),
            Text("Сбросить всё", red=True, on_click=lambda *_: self.reset(False))]


class PluginCore(NativeProfile, SettingsManager, ChatIntegration, VisualProfileEngine, Diagnostics, BasePlugin):
    def on_plugin_load(self):
        self.active = True
        self.dialogs = []
        self.auth = self.job = None
        self.animation = "не проверялась"
        self.install_profile()
        self.menu = self.add_menu_item(MenuItemData(menu_type=MenuItemType.CHAT_ACTION_MENU,
            text="✦ AI · BYGAEV", on_click=lambda *_: run_on_ui_thread(self.actions)))

        self.profile_menu = self.add_menu_item(MenuItemData(
            menu_type=MenuItemType.PROFILE_ACTION_MENU, text="BYGAEV · Обновить оформление",
            on_click=lambda *_: run_on_ui_thread(self.open_local_profile)))

    def open_local_profile(self):
        if self.active:
            view = self.owner()
            if view is None:
                self.note("Откройте свой профиль заново. Если оформление не появилось, проверьте диагностику BYGAEV.")
                return
            from types import SimpleNamespace
            self.resume_profile(SimpleNamespace(thisObject=view))

    def on_plugin_unload(self):
        self.active = False
        self.auth = None
        self.cancel()
        self.gift_ticket = None
        for handle in self.native_hooks:
            try:
                self.unhook_method(handle)
            except Exception:
                pass
        self.native_hooks = []
        run_on_ui_thread(self.clear_native)
        if self.profile_menu:
            self.remove_menu_item(self.profile_menu)
            self.profile_menu = None
        if self.menu:
            self.remove_menu_item(self.menu)
            self.menu = None
        dialogs, self.dialogs = self.dialogs, []
        run_on_ui_thread(lambda: [d.dismiss() for d in dialogs])

    def cancel(self, *_):
        if self.job:
            self.job.cancel()
            self.job = None

    def present(self, dialog, cleanup=None):
        def dismissed(*_):
            if dialog in self.dialogs:
                self.dialogs.remove(dialog)
            if cleanup:
                cleanup()
        if self.active:
            self.dialogs.append(dialog)
            dialog.set_on_dismiss_listener(dismissed)
            dialog.show()
        elif cleanup:
            cleanup()

    def box(self, title, message=None):
        dialog = AlertDialogBuilder(CompatibilityLayer.context())
        dialog.set_title(title)
        if message is not None:
            dialog.set_message(message)
        return dialog

    def note(self, message):
        self.present(self.box("BYGAEV", message).set_positive_button("Понятно"))
