import ast
import io
import json
import os
from pathlib import Path
import runpy
import sys
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch
from types import SimpleNamespace
from backend import gateway as server

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "bygaev_visual_ai.plugin"


class Base:
    def __init__(self):
        self.prefs = {}
        self.get_setting = self.prefs.get
        self.add_menu_item = Mock(side_effect=lambda item: {1: "ai", 2: "profile"}[item.menu_type])
        self.remove_menu_item = Mock()

    def set_setting(self, key, value):
        self.prefs[key] = value

    def import_settings(self, data, reload_settings):
        self.prefs.update(data)


class Dialog:
    def __init__(self, context):
        self.events = {}

    def __getattr__(self, key):
        def set_value(*values):
            self.events[key] = values
            return self
        return set_value

    def dismiss(self):
        self.events["set_on_dismiss_listener"][0](self)

    def positive(self):
        self.events["set_positive_button"][1](self, -1)
        self.dismiss()


def load():
    modules = dict(base_plugin=SimpleNamespace(BasePlugin=Base, MenuItemType=SimpleNamespace(CHAT_ACTION_MENU=1, PROFILE_ACTION_MENU=2),
                                              MenuItemData=SimpleNamespace),
                   android_utils=SimpleNamespace(copy_to_clipboard=Mock(), run_on_ui_thread=lambda fn: fn()),
                   client_utils=SimpleNamespace(get_last_fragment=Mock()))
    modules["ui.alert"] = SimpleNamespace(AlertDialogBuilder=Dialog)
    modules["ui.settings"] = SimpleNamespace(**{key: Mock() for key in "Switch Input Header Selector Divider Text".split()})
    with patch.dict(sys.modules, modules):
        return runpy.run_path(str(PLUGIN))


class Mobile(unittest.TestCase):
    def setUp(self):
        self.m = load()
        self.p = self.m["PluginCore"]()
        self.p.on_plugin_load()
        self.addCleanup(self.p.on_plugin_unload)
        self.p.prefs.update(enabled=True, host="ai.example.org")
        self.p.auth = ("ai.example.org", "x"*32)

    def test_import_load_settings_unload(self):
        self.assertTrue(self.p.create_settings() and self.p.visual_settings() and self.p.ai_settings())
        self.p.actions()
        self.assertEqual(len(self.p.dialogs[-1].events["set_items"][0]), 9)
        self.p.on_plugin_unload()
        self.p.remove_menu_item.assert_any_call("ai")
        self.p.remove_menu_item.assert_any_call("profile")
        self.assertFalse(self.p.dialogs or self.p.auth)

    def test_profile_shortcut(self):
        self.p.resume_profile = Mock()
        self.p.owner = Mock(return_value=object())
        item = self.p.add_menu_item.call_args_list[1].args[0]
        self.assertEqual(item.menu_type, 2)
        item.on_click({})
        self.p.resume_profile.assert_called_once()
        self.p.add_gift()
        item.on_click({})
        self.assertEqual(self.p.resume_profile.call_count, 2)
        self.p.on_plugin_unload()
        item.on_click({})
        self.assertEqual(self.p.resume_profile.call_count, 2)

    def test_own_profile_only(self):
        other = SimpleNamespace(myProfile=False)
        with patch.dict(sys.modules, {"java.lang.ref": SimpleNamespace(WeakReference=Mock())}):
            self.p.resume_profile(SimpleNamespace(thisObject=other))
        self.assertIsNone(self.p.owner_ref)
        self.p.paint_phone = Mock()
        adapter = object()
        row = object()
        self.p.owner = Mock(return_value=object())
        self.p.read_view = lambda obj, name: {"listAdapter":adapter, "phoneRow":4}[name]
        for target, position in [(object(),4),(adapter,2),(adapter,4)]:
            self.p.bind_phone(SimpleNamespace(thisObject=target,args=[SimpleNamespace(itemView=row),position]))
        self.p.paint_phone.assert_called_once_with(row)

    def test_phone_keeps_native_subtitle(self):
        cell = Mock()
        cell.textView.getText.return_value = "old"
        self.p.phone = "+888 00000000"
        weak = SimpleNamespace(WeakReference=lambda v: SimpleNamespace(get=lambda: v))
        with patch.dict(sys.modules, {"java.lang.ref": weak}):
            self.p.paint_phone(cell)
            cell.textView.setText.assert_called_once_with(self.p.phone)
            cell.valueTextView.setText.assert_not_called()
            cell.addView.assert_not_called()
            cell.textView.getText.return_value = self.p.phone
            self.p.restore_phone(True)
            cell.textView.setText.assert_called_with("old")

    def test_grid_inserts_after_owned_gifts_only(self):
        class Items(list):
            size = list.__len__
            get = list.__getitem__
            add = list.insert
        owner = object()
        page = SimpleNamespace(isCollection=False, isReordering=lambda: False,
                               parent=SimpleNamespace(fragment=owner),
                               list=SimpleNamespace(loading=False, endReached=True, hasFilters=lambda: False,
                                                    gifts=Items(["A","B","C"])))
        self.p.owner = lambda: owner
        self.p.read_view = getattr
        self.p.rows = [[1,0,1,"1"], [0,0,1,"2"]]
        self.p.media = {"DurovsCap-1":"tgs"}
        self.p.tile_items = Mock(return_value=["cap"])
        footer = SimpleNamespace(spanCount=-1)
        items = Items(["space","A","B","C",footer])
        param = SimpleNamespace(thisObject=page, args=[items, None])
        page.isCollection = True
        self.p.fill_grid(param)
        page.isCollection = False
        page.parent.fragment = object()
        self.p.fill_grid(param)
        page.parent.fragment = owner
        page.list.loading = True
        self.p.fill_grid(param)
        page.list.loading = False
        page.isReordering = lambda: True
        self.p.fill_grid(param)
        self.p.tile_items.assert_not_called()
        page.isReordering = lambda: False
        self.p.fill_grid(param)
        self.p.tile_items.assert_called_once_with(page, [self.p.rows[0]])
        self.assertEqual(items, ["space","A","B","C","cap",footer])
        self.assertEqual(page.list.gifts, ["A","B","C"])

    def test_pins_geometry(self):
        points = self.m["pin_positions"]
        for w in [300, 320, 360, 390, 480, 600]:
            for d in [1, 1.65, 3]:
                args = (w*d, (w/2-48)*d, 70*d, 96*d, d)
                all_slots = points(*args, set())
                self.assertEqual(len(all_slots), 6)
                for i, (x, y) in enumerate(all_slots):
                    self.assertTrue(0 <= x and x+36*d <= w*d)
                    self.assertGreaterEqual(abs(x+18*d-w*d/2), 66*d)
                    for a, b in all_slots[:i]:
                        self.assertGreaterEqual((a-x)**2 + (b-y)**2, (36*d)**2)
                self.assertEqual(points(*args, {0,3}), all_slots[2:])
        self.assertFalse(points(360, 40, 0, 40, 1, set()))
        self.assertFalse(points(360, 25, 0, 310, 1, set()))

    def test_collectible_fields(self):
        info = self.m["gift_details"]('<stop stop-color="#55c49c"><stop stop-color="#3b9977">'
            '<th>Owner</th><td>private</td><th>Model</th><td>Nurse <mark>1.8%</mark></td>'
            '<th>Quantity</th><td>56&nbsp;287/57&nbsp;724 issued</td>')
        self.assertEqual(info, {"Model":"Nurse 1.8%", "Quantity":"56 287/57 724",
                                "colors":["#55c49c","#3b9977"]})
        self.assertEqual(self.m["gift_details"](""), {})

    def test_price_and_wallet_labels(self):
        self.assertEqual(self.p.wallet_label(), "bygaev.ton")
        self.p.prefs.update(gift=1, serial="1", sample_price="12,25")
        self.p.set_gift_price()
        self.p.prefs.update(gift=3, sample_price="55", sample_unit=1)
        self.p.set_gift_price()
        self.assertEqual(self.p.saved_map("gift_prices"), {"ToyBear-1":"55 ⭐", "DurovsCap-1":"12.25 TON"})
        self.p.prefs.update(sample_price="3.3", wallet_label="https://example.org")
        self.p.set_gift_price()
        self.assertEqual(self.p.saved_map("gift_prices")["ToyBear-1"], "55 ⭐")
        self.assertEqual(self.p.wallet_label(), "")
        self.p.prefs.update(sample_price="")
        self.p.set_gift_price()
        self.assertEqual(self.p.saved_map("gift_prices"), {"DurovsCap-1":"12.25 TON"})

    def test_public_media(self):
        import gzip
        key = self.m["gift_key"]([1, 0, 0, "001"])
        self.assertEqual(key, "DurovsCap-1")
        with patch("urllib.request.build_opener") as conn:
            data = conn.return_value.open.return_value.__enter__.return_value
            data.status = 200
            html = b'tgme_gift_model <source type="application/x-tgsticker" srcset="https://cdn4.telesco.pe/file/sticker.tgs?token=example">'
            data.read.side_effect = [html, gzip.compress(b'{"w":512,"h":512,"layers":[{}]}'), html.replace(b"telesco.pe", b"example.org")]
            self.assertTrue(self.m["public_gift"](key))
            with self.assertRaises(ValueError):
                self.m["public_gift"](key)
            with self.assertRaises(ValueError):
                self.m["public_gift"]("../other")

    def test_storage_and_reset(self):
        self.p.prefs.update(serial="42", gift=4)
        self.p.add_gift()
        self.p.add_gift()
        other = self.m["PluginCore"]()
        other.prefs.update(json.loads(json.dumps(self.p.prefs)))
        other.get_setting = other.prefs.get
        self.assertEqual(other.collection(), [[4, 0, 1, "42"]])
        self.p.reset(True)
        self.p.dialogs[-1].positive()
        self.assertFalse(self.p.collection())
        self.assertTrue(self.p.get_setting("enabled"))

    def test_consent_and_no_auto_send(self):
        field = Mock()
        layer = self.m["CompatibilityLayer"]
        layer.draft = Mock(return_value=(42, "hello", field))
        with patch.object(self.m["AIProvider"], "perform") as perform, patch.object(threading.Thread, "start", lambda t: t.run()):
            self.p.confirm(0)
            perform.assert_not_called()
            self.p.dialogs[-1].positive()
            host, token, body, done = perform.call_args.args
            self.assertEqual(set(body), set("mode model text language prompt length style count cents".split()))
            self.assertEqual(body["text"], "hello")
            done("answer\n", None)
            self.assertFalse(field.mock_calls)
            self.p.dialogs[-1].positive()
            field.setFieldText.assert_called_once_with("answer", True)
            self.p.confirm(1)
            self.p.dialogs[-1].positive()
            perform.call_args.args[-1]("new answer", None)
            layer.draft.return_value = (43, "hello", field)
            self.p.dialogs[-1].positive()
            self.assertEqual(len(field.mock_calls), 1)

    def test_cancel_late_response(self):
        with patch.object(self.m["AIProvider"], "perform") as perform, patch.object(threading.Thread, "start", lambda t: t.run()):
            self.p.start("ai.example.org")
            job = self.p.job
            self.p.dialogs[-1].dismiss()
            perform.call_args.args[-1]("late", None)
            self.assertTrue(job.stopped.is_set())
            self.assertFalse(self.p.dialogs)

    def test_network_and_sanitized_errors(self):
        for error in [401, 403, 429, 504, TimeoutError(), OSError("private-detail")]:
            with patch("http.client.HTTPSConnection") as conn:
                if type(error) is int:
                    conn.return_value.getresponse.return_value.status = error
                else:
                    conn.return_value.connect.side_effect = error
                cb = Mock()
                self.m["AIProvider"]().perform("ai.example.org", "temporary", None, cb)
                message = cb.call_args.args[1]
                self.assertTrue(message)
                self.assertNotIn("private-detail", message)
                conn.return_value.close.assert_called_once()

    def test_static_privacy(self):
        tree = ast.parse(PLUGIN.read_text())
        forbidden = {"sendMessage", "send_message", "getMessagesController", "add_on_send_message_hook", "log"}
        self.assertFalse({x.attr for x in ast.walk(tree) if isinstance(x, ast.Attribute)} & forbidden)
        self.assertNotIn("OPENAI_API_KEY", PLUGIN.read_text())
        self.assertNotIn("auth", self.m["DEFAULTS"])


class Gateway(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = patch.dict(os.environ, dict(DB_PATH=tmp.name+"/db", GATEWAY_TOKEN="x"*32, DAILY_REQUESTS="30",
                                          DAILY_CENTS="50"), clear=True)
        env.start()
        self.addCleanup(env.stop)
        self.data = dict(mode=0, model=next(iter(server.RATES)), length=0, language="ru", style="Обычно",
                         prompt="", text="test", count=20, cents=30)

    def call(self, endpoint="/generate", token="x"*32):
        raw = json.dumps(self.data).encode()
        start = Mock()
        response = server.application(dict(HTTP_AUTHORIZATION="Bearer "+token, CONTENT_TYPE="application/json",
            REQUEST_METHOD="POST", PATH_INFO=endpoint, CONTENT_LENGTH=str(len(raw)), **{"wsgi.input": io.BytesIO(raw)}), start)
        return int(start.call_args.args[0][:3]), json.loads(response[0])

    def test_auth_validation(self):
        self.assertEqual(self.call(token="wrong")[0], 401)
        self.data.update(mode=-1)
        self.assertEqual(self.call()[0], 400)
        self.data.update(mode=0, model="other")
        self.assertEqual(self.call()[0], 422)

    @patch.object(server, "upstream")
    def test_all_modes(self, api):
        api.return_value = dict(status="completed", output=[dict(type="message", content=[dict(type="output_text", text="да")])])
        for i in range(9):
            self.data["mode"] = i
            self.assertEqual(self.call(), (200, {"answer": "да"}))
            route, body = api.call_args.args
            self.assertEqual(route, "responses")
            self.assertFalse(body["store"])
            self.assertNotIn("tools", body)
            self.assertEqual(body["input"], "test")

    @patch.object(server, "upstream")
    def test_limits_and_timeout(self, api):
        self.data.update(count=1)
        api.side_effect = TimeoutError("secret")
        self.assertEqual(self.call(), (504, {"error": 504}))
        self.assertEqual(self.call()[0], 429)
        self.data.update(count=10, cents=1, length=2)
        self.assertEqual(self.call()[0], 429)
        api.assert_called_once()

    @patch.object(server, "upstream")
    def test_models(self, api):
        api.return_value = {"data": [{"id": "unlisted"}, {"id": self.data["model"]}]}
        self.assertEqual(self.call("/check"), (200, {"models": [self.data["model"]]}))
