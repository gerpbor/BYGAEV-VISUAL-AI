TGS = ()
GIFTS = ["Plush Pepe", "Durov’s Cap", "Heart Locket", "Toy Bear", "Scared Cat", "Crystal", "Lucky Star"]
PALETTE = ["#393065", "#165857", "#812F51", "#22436F", "#45362F"]
PATTERNS = ["", "✧    ·    ✦    ·    ✧", "◇   ◈   ◇   ◈   ◇", "♡   ·   ♡   ·   ♡"]


def digits(value, default, limit):
    return re.sub("[^0-9]", "", str(value))[:limit] or default


class GiftPreviewEngine:
    def mount(self, context, layout, model, size, resources, encoded=None, key=None):
        from android.widget import ImageView
        from android.widget import TextView
        view = ImageView(context)
        layout.addView(view, size, size)
        cache = context.getCacheDir()

        def attach(art):
            if resources["closed"] or not self.active:
                if art is not None:
                    self.release({"arts": [art]})
                return
            if art is None:
                self.animation = "резервные значки"
                fallback = TextView(context)
                fallback.setGravity(17)
                fallback.setTextSize(16.0 if encoded else 52.0)
                fallback.setText("Ошибка" if encoded else ["🐸", "🧢", "💝", "🧸", "🙀", "💎", "⭐"][model])
                layout.addView(fallback, layout.indexOfChild(view), size, size)
                layout.removeView(view)
                return
            resources["arts"].append(art)
            view.setImageDrawable(art)
            art.setAutoRepeat(1)
            art.start()

        def prepare():
            art = None
            try:
                from java.io import File
                from org.telegram.ui.Components import RLottieDrawable
                doc = gzip.decompress(base64.b64decode(encoded or TGS[model])).decode()
                path = File(cache, "bygaev-v1-" + (key or str(model)) + ".tgs")
                try:
                    art = RLottieDrawable(path, doc, size, size, None, False, None, 0, False)
                except TypeError:
                    art = RLottieDrawable(path, doc, size, size, None, False, None, 0)
                if art.getFramesCount() < 2:
                    art.recycle(False)
                    art = None
            except Exception:
                art = None
            run_on_ui_thread(lambda: attach(art))
        threading.Thread(target=prepare, daemon=True).start()

    @staticmethod
    def release(resources):
        resources["closed"] = True
        while resources["arts"]:
            art = resources["arts"].pop()
            try:
                art.stop()
                art.recycle(True)
            except Exception:
                pass


class VisualProfileEngine(GiftPreviewEngine):
    def selected(self):
        return [self.get_setting("gift", 0), self.get_setting("bg", 0),
                self.get_setting("pattern", 1), digits(self.get_setting("serial", "1"), "1", 9)]

    def collection(self):
        try:
            rows = json.loads(self.get_setting("collection", "[]"))
            return [r for r in rows if isinstance(r, list) and len(r) == 4 and
                    all(type(x) is int and 0 <= x < n for x, n in zip(r, (7, 5, 4))) and
                    isinstance(r[3], str) and re.fullmatch("[0-9]{1,9}", r[3])][:6]
        except Exception:
            return []

    def add_gift(self, *_):
        rows, new = self.collection(), self.selected()
        if new in rows:
            rows.remove(new)
        if len(rows) >= 6:
            return self.note("На витрине шесть подарков. Удалите один из них.")
        self.set_setting("collection", json.dumps([new] + rows))
        self.note("Подарок в начале локальной витрины.")

    def manage(self, *_):
        rows = self.collection()
        if not rows:
            return self.note("Добавьте подарок в витрину.")
        def pick(_, index):
            item = rows[index]
            def update(first):
                rows.remove(item)
                if first:
                    rows.insert(0, item)
                self.set_setting("collection", json.dumps(rows))
            dialog = self.box(GIFTS[item[0]] + " #" + item[3])
            dialog.set_positive_button("В начало", lambda *_: update(True))
            dialog.set_negative_button("Удалить", lambda *_: update(False))
            self.present(dialog)
        self.present(self.box("Управление витриной").set_items(
            [GIFTS[r[0]] + " #" + r[3] for r in rows], pick))

    def preview(self, showcase=False):
        from android.widget import LinearLayout, TextView, ScrollView
        from android.graphics import Color
        from android.graphics.drawable import GradientDrawable
        ctx = CompatibilityLayer.context()
        density = ctx.getResources().getDisplayMetrics().density
        def dp(x):
            return int(x * density + .5)
        scroll = ScrollView(ctx)
        column = LinearLayout(ctx)
        column.setOrientation(1)
        column.setPadding(dp(18), 0, dp(18), dp(12))
        scroll.addView(column)
        resources = {"closed": False, "arts": []}
        rows = self.collection() if showcase else [self.selected()]
        if not rows:
            return self.note("Витрина пуста.")
        originals = self.originals()
        self.animation = "TGS"
        def label(parent, text, size, color="#FFFFFF"):
            view = TextView(ctx)
            view.setGravity(17)
            view.setTextColor(Color.parseColor(color))
            view.setTextSize(float(size))
            view.setText(text)
            parent.addView(view, -1, -2)
        try:
            for index, (model, bg, pattern, serial) in enumerate(rows):
                card = LinearLayout(ctx)
                card.setOrientation(1)
                card.setGravity(17)
                card.setPadding(dp(8), dp(14), dp(8), dp(14))
                surface = GradientDrawable()
                surface.setCornerRadius(float(dp(20)))
                surface.setColor(Color.parseColor(PALETTE[bg]))
                card.setBackground(surface)
                if index:
                    column.addView(TextView(ctx), -1, dp(10))
                column.addView(card, -1, -2)
                if not index:
                    premium = "   ★ Premium" if self.get_setting("star", True) else ""
                    label(card, "BYGAEV" + premium, 19, "#FFE6A5")
                    label(card, "+888 " + digits(self.get_setting("phone", "12345678"), "12345678", 8), 15)
                if pattern:
                    label(card, PATTERNS[pattern], 17, "#AEFFFFFF")
                try:
                    key = gift_key(rows[index])
                    self.mount(ctx, card, model, dp(112 if showcase else 164), resources,
                               originals.get(key), key if key in originals else None)
                except Exception:
                    self.animation = "резервные значки"
                    label(card, ["🐸", "🧢", "💝", "🧸", "🙀", "💎", "⭐"][model], 56)
                label(card, GIFTS[model] + "  #" + serial, 18)
                if pattern:
                    label(card, PATTERNS[pattern], 15, "#AEFFFFFF")
                label(card, "ЛОКАЛЬНЫЙ ПРЕДПРОСМОТР", 11, "#CDFFFFFF")
            dialog = self.box("Локальная витрина" if showcase else "Локальный профиль")
            dialog.set_view(scroll, dp(385 if showcase else 335))
            self.present(dialog.set_positive_button("Закрыть"), lambda: self.release(resources))
        except Exception:
            self.release(resources)
            self.note("Не удалось открыть карточку в этой версии клиента.")
