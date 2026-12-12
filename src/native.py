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
        self.grid = None
        self.grid_status = "нет обработчика"
        self.native_status = "нет поддержки"
        self.owner_ref = self.badge = self.phone_row = self.gift_ticket = None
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
            page = find_class("org.telegram.ui.Gifts.ProfileGiftsContainer$Page")
            if page is not None:
                handles = self.hook_all_methods(page, "fillItems", after=self.fill_grid) or []
                if handles:
                    self.native_hooks.extend(handles)
                    self.grid_status = "ожидание вкладки"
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
            run_on_ui_thread(lambda: self.refresh_grid(view) if self.active and self.owner() == view else None)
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
            from java.lang.ref import WeakReference
            star = name.getContext().getDrawable(R.drawable.msg_premium_liststar).mutate()
            star.setColorFilter(-10177025, PorterDuff.Mode.SRC_IN)
            self.badge = (WeakReference(name), star)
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
            if self.phone_row and self.phone_row[0].get() == cell:
                self.restore_phone(False)
            if int(param.args[1]) == int(self.read_view(view, "phoneRow")):
                self.paint_phone(cell)
        except Exception:
            self.native_status = "строка телефона недоступна"

    def paint_phone(self, cell):
        from java.lang.ref import WeakReference
        if self.phone_row:
            self.restore_phone(True)
        self.phone_row = (WeakReference(cell), cell.textView.getText())
        cell.textView.setText(self.phone)

    def restore_phone(self, restore):
        if self.phone_row:
            ref, original = self.phone_row
            self.phone_row = None
            cell = ref.get()
            if restore and cell is not None and str(cell.textView.getText()) == self.phone:
                cell.textView.setText(original)

    def grid_rows(self):
        return [r for r in self.rows if gift_key(r) in self.media]

    def refresh_grid(self, view):
        try:
            page = view.sharedMediaLayout.giftsContainer.getCurrentPage()
            if page is not None and not page.isCollection:
                page.update(False)
        except Exception:
            # The tab may be created lazily. fillItems handles its first visit.
            pass

    def grid_tile(self, page, row, resources):
        from android.widget import LinearLayout, TextView
        from android.graphics import Color
        from android.graphics.drawable import GradientDrawable
        from android_utils import OnClickListener
        ctx = page.getContext()
        density = ctx.getResources().getDisplayMetrics().density
        def dp(x):
            return round(x * density)
        tile = LinearLayout(ctx)
        tile.setGravity(17)
        tile.setOrientation(1)
        bg = GradientDrawable()
        bg.setColor(Color.parseColor(PALETTE[row[1]]))
        bg.setCornerRadius(float(dp(11)))
        tile.setBackground(bg)
        tile.setContentDescription(GIFTS[row[0]] + " #" + row[3])
        key = gift_key(row)
        self.mount(ctx, tile, row[0], dp(78), resources, self.media[key], key)
        serial = TextView(ctx)
        serial.setTextSize(11.0)
        serial.setTextColor(-1)
        serial.setGravity(17)
        serial.setText("#" + row[3])
        tile.addView(serial, -1, dp(18))
        tile.setOnClickListener(OnClickListener(lambda *_: self.inspect_gift(row)))
        return tile

    def inspect_gift(self, row):
        if not self.active or gift_key(row) not in self.media:
            return
        from android.widget import LinearLayout
        ctx = CompatibilityLayer.context()
        layout = LinearLayout(ctx)
        layout.setGravity(17)
        size = round(190 * ctx.getResources().getDisplayMetrics().density)
        resources = {"closed": False, "arts": []}
        key = gift_key(row)
        self.mount(ctx, layout, row[0], size, resources, self.media[key], key)
        dialog = self.box(GIFTS[row[0]] + " #" + row[3], "Предпросмотр оформления")
        dialog.set_view(layout, size)
        self.present(dialog.set_positive_button("Закрыть"), lambda: self.release(resources))

    def tile_items(self, page, rows):
        from org.telegram.ui.Components import UItem
        from java.lang.ref import WeakReference
        if self.grid and self.grid[0].get() == page:
            return self.grid[1]
        self.release_grid()
        resources = {"closed": False, "arts": []}
        tiles = []
        self.grid = (WeakReference(page), tiles, resources)
        try:
            for index, row in enumerate(rows):
                tile = self.grid_tile(page, row, resources)
                item = UItem.asCustom(tile, 106)
                item.id = -719500 - index
                item.setSpanCount(1)
                item.setTransparent(True)
                tiles.append(item)
        except Exception:
            self.release_grid()
            raise
        return tiles

    def fill_grid(self, param):
        try:
            owner = self.owner()
            if not self.active or owner is None or not self.media:
                return
            page = param.thisObject
            if page.isCollection or page.isReordering() or page.list is None:
                return
            container = self.read_view(page, "parent")
            if container is None or self.read_view(container, "fragment") != owner:
                return
            if page.list.hasFilters() or page.list.loading or not page.list.endReached:
                return
            rows = self.grid_rows()
            if not rows:
                self.grid_status = "нет загрузок для витрины"
                return
            items = param.args[0]
            # Preserve the leading spacer, native gifts and their adapter positions.
            # The client's full-width footer begins after the last gift.
            pos = 1 + page.list.gifts.size()
            if items.size() <= pos or items.get(pos).spanCount == 1:
                return
            for tile in self.tile_items(page, rows):
                items.add(pos, tile)
                pos += 1
            self.grid_status = "добавлено: " + str(len(rows))
        except Exception as exc:
            self.grid_status = "ошибка сетки " + type(exc).__name__

    def release_grid(self):
        if self.grid:
            ref, tiles, resources = self.grid
            self.grid = None
            for item in tiles:
                item.view.setOnClickListener(None)
            self.release(resources)

    def destroy_profile(self, param):
        if param.thisObject == self.owner():
            self.clear_native(False)

    def clear_native(self, refresh=True):
        owner = self.owner()
        self.owner_ref = None
        self.media = {}
        self.restore_phone(True)
        if self.badge:
            ref, star = self.badge
            self.badge = None
            name = ref.get()
            if name is not None and name.getLeftDrawable() == star:
                name.setLeftDrawable(0)
        if self.grid:
            page = self.grid[0].get()
            self.release_grid()
            if refresh and owner is not None and page is not None:
                try:
                    page.update(False)
                except Exception:
                    pass
