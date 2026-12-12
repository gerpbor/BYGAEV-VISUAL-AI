# Public collectible media only. No account, Telegram RPC, or chat access.
SLUGS = ("PlushPepe", "DurovsCap", "HeartLocket", "ToyBear", "ScaredCat")


def gift_key(row):
    model, _, _, serial = row
    if 0 <= model < len(SLUGS) and int(serial) > 0:
        return SLUGS[model] + "-" + str(int(serial))
    return ""


def public_gift(key, details=None):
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
    if details is not None:
        details.update(gift_details(page))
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


def gift_details(page):
    import html
    info = {}
    for field in ("Model", "Backdrop", "Symbol", "Quantity"):
        match = re.search(r"<th>" + field + r"</th>\s*<td>(.*?)</td>", page, re.S)
        if match:
            plain = html.unescape(re.sub(r"<[^>]*>", " ", match.group(1)))
            info[field] = " ".join(plain.replace(" issued", "").split())[:64]
    colors = re.findall(r'<stop\s+stop-color="(#[0-9a-fA-F]{6})"', page)
    if len(colors) >= 2:
        info["colors"] = colors[:2]
    return info


def pin_positions(width, x, y, size, density, occupied):
    # Return top-left coordinates in the same frame as the 100 dp avatar.
    if width <= 0 or size < 65 * density or size > 142 * density:
        return []
    center = x + size / 2
    radius = size / 2
    unit = 36 * density
    room = min(center, width - center) - radius
    if room < unit + 4 * density:
        return []
    near = radius + unit * .55
    far = radius + room * .69
    result = []
    for slot, direction, distance, level in (
        (0, -1, far, .40), (3, 1, far, .40),
        (2, -1, near, .88), (5, 1, near, .88),
        (1, -1, near, .02), (4, 1, near, .02),
    ):
        if slot in occupied:
            continue
        left = center + direction * distance - unit / 2
        top = y + size * level - unit / 2
        if left < 0 or left + unit > width or top < 0:
            continue
        if all((px-left)**2 + (py-top)**2 >= unit**2 for px, py in result):
            result.append((left, top))
    return result


class GiftPresentation:
    def saved_map(self, name):
        try:
            values = json.loads(self.get_setting(name, "{}"))
            return values if isinstance(values, dict) else {}
        except Exception:
            return {}

    def set_gift_price(self, *_):
        key = gift_key(self.selected())
        raw = str(self.get_setting("sample_price", "")).strip().replace(",", ".")
        unit = ("TON", "⭐")[self.get_setting("sample_unit", 0)]
        if not key:
            return self.note("Выберите коллекционный подарок и номер.")
        if raw and not re.fullmatch(r"[0-9]{1,9}" + (r"(?:\.[0-9]{1,4})?" if unit == "TON" else ""), raw):
            return self.note("Введите цену цифрами. Для звёзд нужно целое число.")
        prices = self.saved_map("gift_prices")
        prices.pop(key, None)
        if raw:
            prices[key] = raw + " " + unit
        self.set_setting("gift_prices", json.dumps(prices))
        self.note(key + " · " + prices.get(key, "Цена скрыта"))

    def wallet_label(self):
        value = str(self.get_setting("wallet_label", "bygaev.ton")).strip().lower()
        return value if re.fullmatch(r"[a-z0-9-]{1,63}\.ton", value) else ""

    def attach_pins(self, owner):
        if not self.active or self.owner() != owner or self.pins:
            return
        rows = self.grid_rows()
        if not self.get_setting("avatar_gifts", True) or not rows:
            self.pin_status = "выключено или нет загрузок"
            return
        try:
            from android.widget import LinearLayout, FrameLayout
            anchor = owner.giftsView
            parent = anchor.getParent()
            avatar = self.read_view(owner, "avatarContainer")
            if avatar is None or parent is None:
                self.pin_status = "нет контейнера"
                return
            ctx = parent.getContext()
            density = ctx.getResources().getDisplayMetrics().density
            size = round(36 * density)
            resources = {"closed": False, "arts": []}
            views = []
            self.pins = (anchor, avatar, parent, views, resources, density)
            for row in rows[:6]:
                icon = LinearLayout(ctx)
                icon.setGravity(17)
                icon.setAlpha(0.0)
                icon.setImportantForAccessibility(2)
                parent.addView(icon, parent.indexOfChild(anchor) + 1,
                               FrameLayout.LayoutParams(size, size, 51))
                views.append(icon)
                key = gift_key(row)
                self.mount(ctx, icon, row[0], size, resources, self.media[key], key)
            self.move_pins()
            for delay in (120, 450):
                run_on_ui_thread(self.move_pins, delay)
        except Exception as exc:
            self.detach_pins()
            self.pin_status = "ошибка " + type(exc).__name__

    def move_pins(self, param=None):
        if not self.active or not self.pins:
            return
        if param is not None and param.thisObject != self.owner():
            return
        anchor, avatar, parent, views, _, density = self.pins
        try:
            occupied = set()
            existing = getattr(anchor, "gifts", None)
            if existing is not None:
                for i in range(min(6, existing.size())):
                    occupied.add(int(existing.get(i).position))
            side = avatar.getWidth() * avatar.getScaleX()
            points = pin_positions(parent.getWidth(), avatar.getX(), avatar.getY(), side, density, occupied)
            alpha = max(0., min(1., (side / density - 65.) / 22.))
            alpha *= anchor.getAlpha() * (1. - float(getattr(anchor, "expandProgress", 0.)))
            for i, icon in enumerate(views):
                if i < len(points):
                    icon.setX(float(points[i][0]))
                    icon.setY(float(points[i][1]))
                    icon.setAlpha(float(alpha))
                else:
                    icon.setAlpha(0.0)
            self.pin_status = "позиций: " + str(min(len(views), len(points)))
        except Exception as exc:
            self.pin_status = "размещение: " + type(exc).__name__

    def detach_pins(self):
        if self.pins:
            _, _, parent, views, resources, _ = self.pins
            self.pins = None
            for icon in views:
                if icon.getParent() == parent:
                    parent.removeView(icon)
            self.release(resources)

    def gift_background(self, tile, key, density):
        from android.graphics import Color
        colors = self.attributes.get(key, {}).get("colors")
        try:
            from org.telegram.ui.Gifts import GiftSheet
            bg = GiftSheet.CardBackground(tile, None, True)
            if colors and self.get_setting("gift_gradient", False):
                from org.telegram.tgnet.tl import TL_stars
                style = TL_stars.starGiftAttributeBackdrop()
                style.center_color = Color.parseColor(colors[0])
                style.edge_color = Color.parseColor(colors[1])
                bg.setBackdrop(style)
            tile.setBackground(bg)
        except Exception:
            from android.graphics.drawable import GradientDrawable, InsetDrawable
            from org.telegram.ui.ActionBar import Theme
            bg = GradientDrawable()
            bg.setCornerRadius(11.0 * density)
            bg.setColor(Theme.getColor(Theme.key_windowBackgroundWhite))
            x, y = round(3.33 * density), round(4 * density)
            tile.setBackground(InsetDrawable(bg, x, y, x, y))

    def gift_sheet(self, row):
        from android.widget import LinearLayout, TextView, ScrollView
        from android.graphics import Color, Typeface
        from android.graphics.drawable import GradientDrawable
        from org.telegram.ui.ActionBar import Theme
        from android_utils import OnClickListener
        ctx = CompatibilityLayer.context()
        d = ctx.getResources().getDisplayMetrics().density
        def dp(x):
            return int(x * d + .5)
        def panel(vertical=True):
            view = LinearLayout(ctx)
            view.setOrientation(1 if vertical else 0)
            view.setGravity(17)
            return view
        def label(value, size, color, bold=False, gravity=17):
            t = TextView(ctx)
            t.setText(value)
            t.setTextSize(float(size))
            t.setGravity(gravity)
            t.setTextColor(color)
            if bold:
                t.setTypeface(Typeface.DEFAULT_BOLD)
            return t
        def round_bg(view, color, r):
            bg = GradientDrawable()
            bg.setCornerRadius(float(dp(r)))
            bg.setColor(Color.parseColor(color))
            view.setBackground(bg)
        key = gift_key(row)
        meta = self.attributes.get(key, {})
        dark = Theme.isCurrentThemeDark()
        text = Color.parseColor("#FFFFFF" if dark else "#182334")
        gray = Color.parseColor("#A2B3C4" if dark else "#637386")
        blue = Color.parseColor("#6BBDFF" if dark else "#1677B9")
        scroll = ScrollView(ctx)
        body = panel()
        scroll.addView(body)
        body.setPadding(dp(16), dp(10), dp(16), dp(14))
        banner = panel()
        colors = meta.get("colors") or [PALETTE[row[1]], PALETTE[row[1]]]
        bg = GradientDrawable()
        bg.setColors([Color.parseColor(c) for c in colors])
        bg.setGradientType(GradientDrawable.RADIAL_GRADIENT)
        bg.setGradientRadius(float(dp(185)))
        bg.setCornerRadius(float(dp(18)))
        banner.setBackground(bg)
        banner.setPadding(0, dp(8), 0, dp(16))
        body.addView(banner, -1, -2)
        resources = {"closed": False, "arts": []}
        image_box = panel()
        banner.addView(image_box, -1, dp(136))
        banner.addView(label(GIFTS[row[0]], 22, -1, True), -1, -2)
        banner.addView(label("Коллекционный подарок № " + row[3], 14, -1), -1, dp(25))
        body.addView(label("Предпросмотр оформления", 13, gray), -1, dp(36))
        table = panel()
        round_bg(table, "#223244" if dark else "#EFF3F7", 13)
        body.addView(table, -1, -2)
        entries = [("Кошелёк", self.wallet_label()), ("Модель", meta.get("Model")),
                   ("Фон", meta.get("Backdrop")), ("Узор", meta.get("Symbol")),
                   ("Выпущено", meta.get("Quantity")), ("Цена", self.saved_map("gift_prices").get(key))]
        for name, value in entries:
            if not value:
                continue
            line = panel(False)
            line.setPadding(dp(14), dp(10), dp(14), dp(10))
            line.addView(label(name, 14, gray, gravity=19), dp(101), -2)
            line.addView(label(value, 15, blue if name == "Кошелёк" else text, name == "Цена", 19),
                         LinearLayout.LayoutParams(0, -2, 1.0))
            table.addView(line, -1, -2)
        def cleanup(*_):
            if not resources["closed"]:
                self.release(resources)
        self.mount(ctx, image_box, row[0], dp(136), resources, self.media[key], key)
        sheet = None
        try:
            from java import dynamic_proxy
            from android.content import DialogInterface
            from org.telegram.ui.ActionBar import BottomSheet
            class Closed(dynamic_proxy(DialogInterface.OnDismissListener)):
                def onDismiss(listener, dialog):
                    if sheet in self.dialogs:
                        self.dialogs.remove(sheet)
                    close.setOnClickListener(None)
                    cleanup()
            close = label("Готово", 16, -1, True)
            round_bg(close, "#308FCE", 14)
            lp = LinearLayout.LayoutParams(-1, dp(48))
            lp.topMargin = dp(14)
            body.addView(close, lp)
            sheet = BottomSheet.Builder(ctx).setCustomView(scroll).create()
            sheet.setOnDismissListener(Closed())
            close.setOnClickListener(OnClickListener(lambda *_: sheet.dismiss()))
            self.dialogs.append(sheet)
            sheet.show()
        except Exception:
            if sheet in self.dialogs:
                self.dialogs.remove(sheet)
            if scroll.getParent() is not None:
                scroll.getParent().removeView(scroll)
            if body.getChildCount() > 3:
                body.removeViewAt(3)
            dlg = self.box(GIFTS[row[0]])
            dlg.set_view(scroll, dp(410))
            self.present(dlg.set_positive_button("Готово"), cleanup)


class NativeProfile(GiftPresentation):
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
            details = {}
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
                items = dict(list(items.items())[-6:])
                metadata = self.saved_map("gift_meta")
                metadata[key] = details
                self.set_setting("gift_meta", json.dumps({k: metadata.get(k, {}) for k in items}))
                self.set_setting("originals", json.dumps(items))
                self.note("Сохранено • " + key + "\nОткройте свой профиль заново. Для нескольких подарков добавьте каждый в витрину.")
            def worker():
                try:
                    data = public_gift(key, details)
                except Exception:
                    data = None
                run_on_ui_thread(lambda: finish(data))
            threading.Thread(target=worker, daemon=True).start()
        dialog.set_positive_button("Загрузить", begin)
        self.present(dialog.set_negative_button("Отмена"))

    def install_profile(self):
        self.pins = None
        self.pin_status = "ожидание профиля"
        self.attributes = {}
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
            self.native_hooks.extend(self.hook_all_methods(profile, "needLayout", after=self.move_pins) or [])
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
            self.attributes = self.saved_map("gift_meta")
            self.rows = self.collection() or [self.selected()]
            self.phone = "+888 " + digits(self.get_setting("phone", "12345678"), "12345678", 8)
            self.want_star = self.get_setting("star", True)
            self.native_status = "свой профиль открыт"
            self.update_header(param)
            run_on_ui_thread(lambda: self.attach_pins(view), 60)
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
        from android.widget import LinearLayout
        from android_utils import OnClickListener
        ctx = page.getContext()
        density = ctx.getResources().getDisplayMetrics().density
        tile = LinearLayout(ctx)
        tile.setGravity(17)
        key = gift_key(row)
        self.gift_background(tile, key, density)
        tile.setContentDescription(GIFTS[row[0]] + " #" + row[3])
        self.mount(ctx, tile, row[0], round(80 * density), resources, self.media[key], key)
        tile.setOnClickListener(OnClickListener(lambda *_: self.inspect_gift(row)))
        return tile

    def inspect_gift(self, row):
        if not self.active or gift_key(row) not in self.media:
            return
        try:
            self.gift_sheet(row)
        except Exception as exc:
            self.grid_status = "карточка: " + type(exc).__name__
            self.note("Не удалось открыть карточку подарка в этой сборке.")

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
                item = UItem.asCustom(tile, 120)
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
        self.detach_pins()
        self.attributes = {}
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
