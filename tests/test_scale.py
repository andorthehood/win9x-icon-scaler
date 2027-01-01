import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from scale import CONVERSIONS, load_frames, scale


ROOT = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).parent / "fixtures"
SOURCES = FIXTURES / "source"


class ReferenceTests(unittest.TestCase):
    def test_explorer_pixels(self):
        for windows in ("95", "98"):
            for size in (16, 32):
                captures = sorted((FIXTURES / windows / str(size)).glob("*.png"))
                self.assertTrue(captures)
                for capture in captures:
                    with self.subTest(windows=windows, size=size, image=capture.name):
                        sources = list(SOURCES.glob(capture.stem + ".*"))
                        self.assertTrue(sources)
                        for source in sources:
                            frame, = load_frames(source).values()
                            actual = scale(frame, size, windows=windows)
                            with Image.open(capture) as expected:
                                self.assertEqual(actual.size, expected.size)
                                self.assertEqual(actual.tobytes(), expected.convert("RGBA").tobytes())

    def test_supported_inputs(self):
        for source in sorted(SOURCES.iterdir()):
            with self.subTest(source=source.name):
                with Image.open(source) as image:
                    side = image.width
                if side not in CONVERSIONS:
                    with self.assertRaises(ValueError):
                        load_frames(source)
                    continue
                frame = load_frames(source)[side]
                for size in CONVERSIONS[side]:
                    for windows in ("95", "98"):
                        result = scale(frame, size, windows=windows)
                        self.assertEqual(result.size, (size, size))
                        self.assertEqual(result.mode, "RGBA")
                        self.assertLessEqual(set(result.getchannel("A").getdata()), {0, 255})

    def test_ico_frame_selection(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "frames.ico"
            large = Image.new("RGB", (48, 48), "red")
            medium = Image.new("RGB", (32, 32), "blue")
            large.save(path, sizes=[(32, 32), (48, 48)], append_images=[medium])
            subprocess.run([sys.executable, ROOT / "scale.py", path, Path(folder) / "out.png",
                            "--size", "all"], check=True, capture_output=True)
            for size, source in [(16, medium), (32, large)]:
                with Image.open(Path(folder) / f"out_{size}.png") as result:
                    self.assertEqual(result.tobytes(), scale(source.convert("RGBA"), size).tobytes())


class CommandTests(unittest.TestCase):
    def run_cli(self, *args):
        subprocess.run([sys.executable, ROOT / "scale.py", *args], check=True, capture_output=True)

    def test_all_sizes_and_profiles(self):
        with tempfile.TemporaryDirectory() as folder:
            for windows, source in [("95", "noise48.png"), ("98", "grid.ico")]:
                target = Path(folder) / "result.png"
                self.run_cli(SOURCES / source, target, "--size", "all", "--windows", windows)
                for size in (16, 32):
                    capture = FIXTURES / windows / str(size) / Path(source).with_suffix(".png")
                    with Image.open(target.with_name(f"result_{size}.png")) as actual:
                        with Image.open(capture) as expected:
                            self.assertEqual(actual.tobytes(), expected.tobytes())

    def test_transparent_gif(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "result.gif"
            self.run_cli(SOURCES / "airplane.png", target)
            with Image.open(target) as actual, Image.open(FIXTURES / "95/32/airplane.png") as expected:
                self.assertEqual(actual.convert("RGBA").tobytes(), expected.tobytes())

    def test_all_gifs_validate_before_writing(self):
        # noise48 fits the GIF palette at 16×16 but exceeds it at 32×32.
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "result.gif"
            small = Path(folder) / "result_16.gif"
            for existing in (False, True):
                with self.subTest(existing=existing):
                    if existing:
                        small.write_bytes(b"previous output")
                    result = subprocess.run(
                        [sys.executable, ROOT / "scale.py", SOURCES / "noise48.png",
                         target, "--size", "all"], capture_output=True
                    )
                    self.assertEqual(result.returncode, 2)
                    self.assertIn(b"Too many colors", result.stderr)
                    self.assertFalse((Path(folder) / "result_32.gif").exists())
                    if existing:
                        self.assertEqual(small.read_bytes(), b"previous output")
                    else:
                        self.assertFalse(small.exists())

    def test_all_with_only_32px_source(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "result.png"
            self.run_cli(SOURCES / "noise32.png", target, "--size", "all", "--windows", "98")
            self.assertEqual(list(Path(folder).iterdir()), [Path(folder) / "result_16.png"])
            with Image.open(Path(folder) / "result_16.png") as actual:
                with Image.open(FIXTURES / "98/16/noise32.png") as expected:
                    self.assertEqual(actual.tobytes(), expected.tobytes())

    def test_alpha_cutoff(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "input.png"
            target = Path(folder) / "result.png"
            image = Image.new("RGBA", (32, 32), (255, 0, 0, 127))
            image.paste((0, 0, 255, 128), (0, 0, 2, 2))
            image.save(source)
            self.run_cli(source, target)
            with Image.open(target) as result:
                self.assertEqual(result.size, (16, 16))
                self.assertEqual(result.getpixel((0, 0)), (0, 0, 255, 255))
                self.assertEqual(result.getpixel((1, 0)), (0, 0, 0, 0))
            self.run_cli(source, target, "--size", "16", "--alpha-cutoff", "127")
            with Image.open(target) as result:
                self.assertEqual(result.getpixel((1, 0)), (255, 0, 0, 255))

    def test_reject_unsupported_conversion(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "result.png"
            for source, size in [("noise32.png", "32"), ("noise48.png", "48")]:
                result = subprocess.run([sys.executable, ROOT / "scale.py", SOURCES / source,
                                         target, "--size", size], capture_output=True)
                self.assertEqual(result.returncode, 2)
                self.assertFalse(target.exists())


if __name__ == "__main__":
    unittest.main()
