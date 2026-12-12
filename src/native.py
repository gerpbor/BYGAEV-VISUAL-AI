# Public collectible media only. No account, Telegram RPC, or chat access.
SLUGS = ("PlushPepe", "DurovsCap", "HeartLocket", "ToyBear", "ScaredCat")


def gift_key(row):
    model, _, _, serial = row
    if 0 <= model < len(SLUGS) and int(serial) > 0:
        return SLUGS[model] + "-" + str(int(serial))
    return ""


def public_gift(key):
    import html
    import io
    from urllib.parse import urlsplit
    if not re.fullmatch(r"(?:PlushPepe|DurovsCap|HeartLocket|ToyBear|ScaredCat)-[1-9][0-9]{0,8}", key):
        raise ValueError()

    from urllib.request import build_opener, HTTPRedirectHandler

    class NoRedirect(HTTPRedirectHandler):
        def redirect_request(self, *args):
            return None

    def read(host, path, limit):
        with build_opener(NoRedirect()).open("https://" + host + path, timeout=12) as response:
            data = response.read(limit + 1)
            if response.status != 200 or len(data) > limit:
                raise ValueError()
            return data

    page = read("t.me", "/nft/" + key, 512000).decode()
    source = re.search(r'<source[^>]*type="application/x-tgsticker"[^>]*srcset="([^"]+)"', page)
    if not source or "tgme_gift_model" not in page:
        raise ValueError()
    url = urlsplit(html.unescape(source.group(1)))
    if (url.scheme != "https" or not re.fullmatch(r"cdn[0-9]+\.telesco\.pe", url.netloc)
            or url.path != "/file/sticker.tgs"):
        raise ValueError()
    raw = read(url.netloc, url.path + "?" + url.query, 131072)
    with gzip.GzipFile(fileobj=io.BytesIO(raw)) as stream:
        doc = stream.read(2097153)
    if len(doc) > 2097152:
        raise ValueError()
    obj = json.loads(doc)
    if not obj.get("layers") or not 0 < obj["w"] <= 1024 or not 0 < obj["h"] <= 1024:
        raise ValueError()
    return base64.b64encode(raw).decode()


class NativeProfile:
    def originals(self):
        try:
            value = json.loads(self.get_setting("originals", "{}"))
            return value if isinstance(value, dict) else {}
        except Exception:
            return {}

    def fetch_gift(self, *_):
        row = self.selected()
        key = gift_key(row)
        if not key:
            return self.note("Выберите одну из первых пяти коллекций и номер от 1.")
        url = "https://t.me/nft/" + key
        dialog = self.box("Загрузить оригинал?", url + "\n\nTelegram и его CDN получат запрос для этого подарка. Анимация сохранится локально. Хранятся последние шесть загрузок.")
        def begin(*_):
            ticket = object()
            self.gift_ticket = ticket
            wait = self.box("Загрузка подарка…", key)
            def stop(*_):
                if self.gift_ticket is ticket:
                    self.gift_ticket = None
            self.present(wait.set_negative_button("Отмена", stop), stop)
            def finish(encoded):
                if not self.active or self.gift_ticket is not ticket:
                    return
                self.gift_ticket = None
                wait.dismiss()
                if not encoded:
                    return self.note("Нет доступной анимации. Проверьте сеть и номер на " + url)
                items = self.originals()
                items.pop(key, None)
                items[key] = encoded
                self.set_setting("originals", json.dumps(dict(list(items.items())[-6:])))
                self.note("Сохранено • " + key + "\nОткройте свой профиль заново. Для нескольких подарков добавьте каждый в витрину.")
            def worker():
                try:
                    data = public_gift(key)
                except Exception:
                    data = None
                run_on_ui_thread(lambda: finish(data))
            threading.Thread(target=worker, daemon=True).start()
        dialog.set_positive_button("Загрузить", begin)
        self.present(dialog.set_negative_button("Отмена"))

    def install_profile(self):
        self.native_hooks = []
        self.native_status = "нет поддержки"
        self.owner_ref = self.badge = self.strip = self.gift_ticket = None
        self.media = {}
        try:
            from hook_utils import find_class, get_private_field
            self.read_view = get_private_field
            profile = find_class("org.telegram.ui.ProfileActivity")
            adapter = find_class("org.telegram.ui.ProfileActivity$ListAdapter")
            for cls, name, fn in [(profile, "createView", self.resume_profile),
                                  (profile, "onResume", self.resume_profile),
                                  (profile, "updateProfileData", self.update_header),
                                  (profile, "onFragmentDestroy", self.destroy_profile),
                                  (adapter, "onBindViewHolder", self.bind_phone)]:
                if cls is not None:
                    self.native_hooks.extend(self.hook_all_methods(cls, name, after=fn) or [])
            self.native_status = "обработчиков: " + str(len(self.native_hooks))
        except Exception:
            self.native_status = "не удалось подключить интерфейс"

    def owner(self):
        return self.owner_ref.get() if self.owner_ref is not None else None

    def resume_profile(self, param):
        try:
            from java.lang.ref import WeakReference
            view = param.thisObject
            if not self.active or not getattr(view, "myProfile", False):
                return
            self.clear_native()
            if not self.get_setting("native_profile", True):
                self.native_status = "выключено"
                return
            self.owner_ref = WeakReference(view)
            self.media = self.originals()
            self.rows = self.collection() or [self.selected()]
            self.phone = "+888 " + digits(self.get_setting("phone", "12345678"), "12345678", 8)
            self.want_star = self.get_setting("star", True)
            self.native_status = "свой профиль открыт"
            self.update_header(param)
            self.refresh_phone(view)
        except Exception:
            self.native_status = "не удалось открыть свой профиль"

    def update_header(self, param):
        try:
            view = self.owner()
            if not self.active or view is None or view != param.thisObject or not self.want_star:
                return
            name = self.read_view(view, "nameTextView")
            if name is None or name.getLeftDrawable() is not None:
                return
            from org.telegram.messenger import R
            from android.graphics import PorterDuff
            from android.text import SpannableStringBuilder
            from android.text.style import RelativeSizeSpan
            from java.lang.ref import WeakReference
            star = name.getContext().getDrawable(R.drawable.msg_premium_liststar).mutate()
            star.setColorFilter(-10177025, PorterDuff.Mode.SRC_IN)
            original = name.getText()
            if not original:
                return
            if self.badge and str(original) == self.badge[2]:
                original = self.badge[1]
            label = SpannableStringBuilder(original)
            start = label.length()
            label.append(" · локально")
            label.setSpan(RelativeSizeSpan(0.58), start, label.length(), 33)
            self.badge = (WeakReference(name), original, str(label), star)
            name.setText(label)
            name.setLeftDrawable(star)
        except Exception:
            self.native_status = "звезда недоступна"

    def refresh_phone(self, view):
        listing = self.read_view(view, "listView")
        if listing is None:
            return
        pos = self.read_view(view, "phoneRow")
        if pos is None or int(pos) < 0:
            return
        holder = listing.findViewHolderForAdapterPosition(int(pos))
        if holder is not None:
            self.paint_phone(holder.itemView)

    def bind_phone(self, param):
        try:
            view = self.owner()
            if not self.active or view is None or len(param.args) != 2:
                return
            if self.read_view(view, "listAdapter") != param.thisObject:
                return
            cell = param.args[0].itemView
            if self.strip and self.strip[0].get() == cell:
                self.drop_strip(False)
            if int(param.args[1]) == int(self.read_view(view, "phoneRow")):
                self.paint_phone(cell)
        except Exception:
            self.native_status = "строка телефона недоступна"

    def paint_phone(self, cell):
        from android.widget import FrameLayout, LinearLayout, HorizontalScrollView
        from java.lang.ref import WeakReference
        if self.strip:
            self.drop_strip(True)
        ctx = cell.getContext()
        density = ctx.getResources().getDisplayMetrics().density
        def dp(x):
            return round(x * density)
        scroll = HorizontalScrollView(ctx)
        scroll.setHorizontalScrollBarEnabled(False)
        line = LinearLayout(ctx)
        scroll.addView(line)
        resources = {"closed": False, "arts": []}
        # Only transient UI references are kept for restoring this exact row.
        self.strip = (WeakReference(cell), WeakReference(scroll), resources,
                      cell.textView.getText(), cell.valueTextView.getText())
        cell.textView.setText(self.phone)
        cell.valueTextView.setText("Телефон · локально")
        shown = 0
        for row in self.rows:
            key = gift_key(row)
            if key and key in self.media:
                self.mount(ctx, line, row[0], dp(44), resources, self.media[key], key)
                shown += 1
        if shown:
            width = max(dp(44), min(dp(44 * shown), int(ctx.getResources().getDisplayMetrics().widthPixels * .33)))
            params = FrameLayout.LayoutParams(width, dp(46), 21)
            params.rightMargin = dp(15)
            cell.addView(scroll, params)
        self.native_status = "номер показан, оригиналов: " + str(shown)

    def drop_strip(self, restore):
        if not self.strip:
            return
        ref, child, resources, first, second = self.strip
        self.strip = None
        try:
            cell = ref.get()
            if cell is not None:
                if child.get() is not None:
                    cell.removeView(child.get())
                if restore and str(cell.valueTextView.getText()) == "Телефон · локально":
                    cell.textView.setText(first)
                    cell.valueTextView.setText(second)
        finally:
            self.release(resources)

    def destroy_profile(self, param):
        if param.thisObject == self.owner():
            self.clear_native()

    def clear_native(self):
        self.owner_ref = None
        self.media = {}
        self.drop_strip(True)
        if self.badge:
            ref, original, label, star = self.badge
            self.badge = None
            name = ref.get()
            if name is not None:
                if str(name.getText()) == label:
                    name.setText(original)
                if name.getLeftDrawable() == star:
                    name.setLeftDrawable(0)
