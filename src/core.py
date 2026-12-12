__id__ = "bygaev_visual_ai"
__name__ = "BYGAEV Visual & AI Suite"
__author__ = "BYGAEV"
__description__ = "Локальное оформление своего профиля и AI для черновиков."
__version__ = "1.0.4"
__icon__ = "exteraPlugins/1"
__sdk_version__ = ">=1.4.6.4"
__app_version__ = ">=13.1.1"

import base64
import gzip
import http.client
import json
import re
import socket
import threading

from base_plugin import BasePlugin, MenuItemData, MenuItemType
from android_utils import copy_to_clipboard, run_on_ui_thread
from client_utils import get_last_fragment
from ui.alert import AlertDialogBuilder
from ui.settings import Header, Divider, Input, Switch, Text, Selector


class CompatibilityLayer:
    @staticmethod
    def draft():
        fragment = get_last_fragment()
        field = fragment.getChatActivityEnterView()
        editable = field.getFieldText()
        text = str(editable.toString()) if editable is not None else ""
        return (int(fragment.hashCode()), int(fragment.getDialogId()), int(field.hashCode())), text, field

    @staticmethod
    def context():
        return get_last_fragment().getParentActivity()


class ErrorHandler:
    messages = {400: "Проверьте текст и параметры.", 401: "Неверный код шлюза.",
                403: "Проверьте ключ и права проекта OpenAI.", 409: "Ответ не завершён. Измените длину.",
                413: "Слишком большой запрос.", 422: "Модель или параметры недоступны.",
                429: "Лимит запросов, бюджета или API.", 502: "Ошибка ответа сервиса.",
                503: "Шлюз не настроен.", 504: "Время ожидания истекло."}

    @classmethod
    def describe(cls, err):
        if isinstance(err, TimeoutError):
            return cls.messages[504]
        if isinstance(err, ValueError):
            return cls.messages.get(err.args[0] if err.args else 0, "Неожиданный ответ шлюза.")
        return "Не удалось подключиться. Проверьте сеть, HTTPS и адрес шлюза."


class AIProvider:
    def __init__(self):
        self.stopped = threading.Event()
        self.conn = None

    def cancel(self):
        self.stopped.set()
        sock = getattr(self.conn, "sock", None)
        if sock:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    def perform(self, host, token, body, callback):
        try:
            self.conn = http.client.HTTPSConnection(host, timeout=50)
            if self.stopped.is_set():
                return
            self.conn.connect()
            if self.stopped.is_set():
                return
            self.conn.request("POST", "/check" if body is None else "/generate",
                              json.dumps(body or {}, ensure_ascii=False).encode(),
                              {"Content-Type": "application/json", "Authorization": "Bearer " + token})
            resp = self.conn.getresponse()
            if resp.status != 200:
                raise ValueError(resp.status)
            data = json.loads(resp.read(262144))
            if body is None:
                result = ", ".join(m for m in MODELS if m in data["models"]) or "Нет доступных моделей из списка."
            else:
                result = data["answer"]
                if not isinstance(result, str) or not result.strip():
                    raise ValueError(502)
            error = None
        except Exception as exc:
            result, error = None, ErrorHandler.describe(exc)
        finally:
            if self.conn:
                self.conn.close()
        if not self.stopped.is_set():
            run_on_ui_thread(lambda: callback(result, error))


class Diagnostics:
    last = "Запросов ещё не было"

    def report(self):
        return ("BYGAEV 1.0.4\nПрофиль: " + self.native_status + "\nУ аватара: " + self.pin_status + "\nПодарки: " + self.grid_status + "\nМеню профиля: " + ("добавлено" if self.profile_menu else "недоступно") +
                "\nМеню AI: " + ("добавлено" if self.menu else "недоступно") +
                "\nКод шлюза: " + ("в памяти" if self.auth else "не введён") +
                "\nПоследняя операция: " + self.last + "\nАнимация: " + self.animation)


