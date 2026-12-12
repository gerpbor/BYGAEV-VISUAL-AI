"""Generate original, self-contained TGS badges and assemble the .plugin."""
import ast
import hashlib
import base64
import gzip
import json
from pathlib import Path

ROOT = Path(__file__).parent
ink, cream, rose, gold = "242138", "fff2db", "ff728e", "ffc05d"


def badge(i):
    shapes = []

    def val(k):
        return {"a": 0, "k": k}

    def draw(color, **kwargs):
        rgb = [int(color[n:n+2], 16) / 255 for n in (0, 2, 4)]
        shapes.append(dict(ty="gr", it=[kwargs, dict(ty="fl", c=val(rgb + [1]), o=val(100), r=1),
                                       dict(ty="tr", p=val([0, 0]), a=val([0, 0]), s=val([100, 100]),
                                            r=val(0), o=val(100))]))

    def oval(x, y, w, h, color):
        draw(color, ty="el", p=val([x, y]), s=val([w, h]), d=1)

    def poly(color, *pts):
        zeros = [[0, 0]] * len(pts)
        draw(color, ty="sh", ks=val(dict(i=zeros, o=zeros, v=pts, c=True)))

    if i in (0, 3, 4):
        base = ("70dc99", "", "", "da9256", "a6a1e9")[i]
        for x in (-99, 99):
            if i == 4:
                poly(base, [x*1.52, -147], [x*1.5, 6], [0, -67])
            else:
                oval(x, -65, 118, 122, base)
                oval(x, -65, 74, 74, rose)
        oval(0, 21, 318, 230, base)
        oval(0, 69, 132, 91, cream)
        for x in (-75, 75):
            y = -54 if i == 0 else 0
            oval(x, y, 92, 96, cream)
            oval(x, y, 55, 66, ink)
            oval(x-10, y-13, 16, 20, "ffffff")
            oval(x*1.47, 57, 39, 19, rose)
        oval(0, 60, 53, (18, 0, 0, 35, 67)[i], ink)
    elif i == 1:
        oval(0, 12, 326, 202, ink)
        oval(0, -16, 297, 227, "4778cd")
        oval(0, -127, 43, 21, gold)
        oval(36, 82, 317, 66, "80baff")
        poly(cream, [-45, -32], [64, -77], [28, 22], [6, -12])
    elif i == 2:
        oval(0, -107, 100, 100, gold)
        oval(0, -107, 60, 60, ink)
        for r, c in ((1, gold), (.82, "ec4670")):
            for x in (-70, 70):
                oval(x*r, -28*r, 157*r, 157*r, c)
            poly(c, [-143*r, 0], [143*r, 0], [0, 157*r])
        oval(-62, -49, 48, 28, cream)
        oval(0, 25, 30, 43, gold)
    elif i == 5:
        poly("63cdee", [-169, -38], [-98, -116], [98, -116], [169, -38], [0, 154])
        poly("4370cd", [-169, -38], [169, -38], [0, 154])
        poly("9dfaff", [-74, -38], [0, -116], [74, -38], [0, 154])
    else:
        poly(gold, [0,-162], [49,-56], [166,-42], [86,40], [102,148], [0,95],
             [-102,148], [-86,40], [-166,-42], [-49,-56])
        for x in (-42, 42):
            oval(x, 2, 24, 45, ink)
    for x, y in ((-182,-143), (177,125)):
        poly(cream, [x,y-38], [x+9,y-9], [x+32,y], [x+9,y+8], [x,y+39],
             [x-8,y+8], [x-32,y], [x-8,y-9])
    frames = []
    for t, y, end in [(0, 278, 234), (60, 234, 278)]:
        frames.append(dict(t=t, s=[256,y,0], e=[256,end,0], i=dict(x=.6,y=1), o=dict(x=.4,y=0)))
    frames.append(dict(t=120, s=[256,278,0]))
    ks = dict(o=val(100), r=val(0), p=dict(a=1,k=frames), a=val([0,0,0]), s=val([100,100,100]))
    layer = dict(ty=4, ind=1, nm="Badge", ip=0, op=120, st=0, sr=1, ks=ks, shapes=shapes[::-1])
    doc = dict(tgs=1, v="5.7.4", fr=60, ip=0, op=120, w=512, h=512, assets=[], layers=[layer])
    return gzip.compress(json.dumps(doc, separators=(",",":")).encode(), mtime=0)


if __name__ == "__main__":
    assets = ROOT / "assets"
    assets.mkdir(exist_ok=True)
    data = []
    for i in range(7):
        raw = badge(i)
        (assets / f"{i}.tgs").write_bytes(raw)
        data.append(base64.b64encode(raw).decode())
    parts = [(ROOT / "src" / (name + ".py")).read_text() for name in ("core", "visual", "chat", "native", "settings")]
    code = "\n\n".join(parts).replace("TGS = ()", "TGS = " + repr(tuple(data)))
    compile(code, "bygaev_visual_ai.plugin", "exec")
    (ROOT / "bygaev_visual_ai.plugin").write_text(code)
    # GitPluginRepository schema 1. Hash the exact bytes delivered to the client.
    plugin = ROOT / "bygaev_visual_ai.plugin"
    raw = plugin.read_bytes()
    metadata = {node.targets[0].id: node.value.value for node in ast.parse(raw).body
                if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)
                and isinstance(node.value, ast.Constant)}
    entry = {k: metadata[f"__{k}__"] for k in
             ("id", "name", "version", "author", "description", "icon", "app_version", "sdk_version")}
    entry.update(file=plugin.name, size=len(raw), sha256=hashlib.sha256(raw).hexdigest(),
                 category=["appearance", "chats", "integrations"])
    index = dict(schema=1, name="BYGAEV Visual & AI Suite",
                 homepage="https://github.com/gerpbor/BYGAEV-VISUAL-AI", plugins=[entry])
    (ROOT / "extera-plugins.json").write_text(json.dumps(index, ensure_ascii=False, indent=2) + "\n",
                                              encoding="utf-8")
