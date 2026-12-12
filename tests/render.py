from pathlib import Path
from rlottie_python import LottieAnimation

files = sorted((Path(__file__).resolve().parents[1] / "assets").glob("*.tgs"))
assert len(files) == 7
for file in files:
    assert file.stat().st_size < 65536
    animation = LottieAnimation.from_tgs(str(file))
    assert animation.lottie_animation_get_totalframe() >= 120
    first, middle = [animation.render_pillow_frame(i, width=128, height=128) for i in [0, 60]]
    assert first.getbbox() and first.tobytes() != middle.tobytes()
    print(file.name, "OK")
