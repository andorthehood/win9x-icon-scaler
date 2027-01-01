#!/usr/bin/env python3
"""Scale icons using the Windows 95 and 98 Explorer sampling rules."""

import argparse
from io import BytesIO
from pathlib import Path

from PIL import Image


CONVERSIONS = {32: (16,), 48: (16, 32)}
STEP_48_TO_32 = (47 << 16) // 31


def load_frames(path):
    with Image.open(path) as image:
        if image.format == "ICO":
            frames = {
                side: image.ico.getimage((side, side)).convert("RGBA")
                for side in CONVERSIONS if (side, side) in image.ico.sizes()
            }
        elif image.width == image.height and image.width in CONVERSIONS:
            frames = {image.width: image.convert("RGBA")}
        else:
            frames = {}
        if not frames:
            raise ValueError("Expected a 32×32 or 48×48 source.")
        return frames


def sources_for_outputs(frames):
    """Choose the smallest eligible source frame for each output size."""
    sources = {}
    for side in sorted(frames):
        for size in CONVERSIONS[side]:
            sources.setdefault(size, frames[side])
    return sources


def interpolate(a, b, c, d, fx, fy):
    """Interpolate one channel in 16.16 fixed point, starting at bottom left."""
    if not fx:
        return (a * (65536 - fy) + c * fy) >> 16
    if not fy:
        return (a * (65536 - fx) + b * fx) >> 16
    # Each horizontal product loses its fractional part before addition.
    # Even a uniform color can lose one level in the interior.
    lower = (a * (65536 - fx) >> 16) + (b * fx >> 16)
    upper = (c * (65536 - fx) >> 16) + (d * fx >> 16)
    return (lower * (65536 - fy) + upper * fy) >> 16


def sample_color(pixels, side, size, x, y, windows):
    if side == 32:
        first_row = 1 if windows == "98" and y == 0 else 2 * y
        block = [pixels[2 * x + dx, row] for row in (first_row, 2 * y + 1) for dx in (0, 1)]
        return tuple(sum(channel) // 4 for channel in zip(*block))
    if size == 16:
        return pixels[3 * x + 2, 3 * y + 2]

    left, fx = divmod(x * STEP_48_TO_32, 65536)
    bottom, fy = divmod((31 - y) * STEP_48_TO_32, 65536)
    row = 47 - bottom
    right = left + 1
    # Windows 98 repeats the second source row at the upper edge.
    above = row if windows == "98" and y == 0 else row - 1
    corners = (pixels[left, row], pixels[right, row], pixels[left, above], pixels[right, above])
    return tuple(interpolate(*channel, fx, fy) for channel in zip(*corners))


def visible(mask, side, x, y, bounds):
    # One opaque pixel anywhere in the source block clears the AND bit.
    columns = range(bounds[x], bounds[x + 1])
    rows = range(side - bounds[-1 - y], side - bounds[-2 - y])
    return any(mask[i, j] for j in rows for i in columns)


def scale(image, size, alpha_cutoff=128, windows="95"):
    """Scale RGB and the one-bit transparency mask independently."""
    side = image.width
    if image.height != side or size not in CONVERSIONS.get(side, ()):
        raise ValueError("Supported conversions are 48→32, 48→16 and 32→16.")
    mask = image.getchannel("A").point(lambda a: 255 if a >= alpha_cutoff else 0)
    rgb = Image.new("RGB", image.size)
    rgb.paste(image.convert("RGB"), mask=mask)
    bounds = [(i * side + size // 2) // size for i in range(size + 1)]
    pixels = rgb.load()
    opacity = mask.load()
    result = Image.new("RGBA", (size, size))
    output = result.load()
    for y in range(size):
        for x in range(size):
            channels = sample_color(pixels, side, size, x, y, windows)
            # Explorer expands a 5-bit channel by repeating its low bit.
            color = tuple((c & 248) | (7 if c & 8 else 0) for c in channels)
            if visible(opacity, mask.height, x, y, bounds):
                output[x, y] = (*color, 255)
            elif any(color):
                # The scaled XOR bitmap can extend beyond the AND mask.
                # Preserve the result on a white Explorer background.
                output[x, y] = (*(255 - c for c in color), 255)
    return result


def encode(image, suffix):
    output = BytesIO()
    if suffix == ".png":
        image.save(output, format="PNG")
        return output.getvalue()
    colors = list(dict.fromkeys(image.getdata()))
    if len(colors) > 256:
        raise ValueError("Too many colors for a lossless GIF. Use PNG.")
    indices = {color: index for index, color in enumerate(colors)}
    indexed = Image.new("P", image.size)
    indexed.putpalette([channel for color in colors for channel in color[:3]])
    indexed.putdata([indices[pixel] for pixel in image.getdata()])
    options = {}
    if (0, 0, 0, 0) in indices:
        options["transparency"] = indices[(0, 0, 0, 0)]
    indexed.save(output, format="GIF", optimize=False, **options)
    return output.getvalue()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="32×32 or 48×48 ICO, PNG or GIF")
    parser.add_argument("output", type=Path, help="PNG or GIF output")
    parser.add_argument("--size", choices=["16", "32", "all"],
                        help="output size or all supported reductions (default: largest output)")
    parser.add_argument("--windows", choices=["95", "98"], default="95",
                        help="Explorer version to reproduce (default: 95)")
    parser.add_argument("--alpha-cutoff", type=int, default=128,
                        help="minimum opacity for visible pixels (default: 128)")
    args = parser.parse_args()
    if args.output.suffix.lower() not in (".png", ".gif"):
        parser.error("Output must be PNG or GIF.")
    if not 1 <= args.alpha_cutoff <= 255:
        parser.error("--alpha-cutoff must be between 1 and 255.")
    try:
        sources = sources_for_outputs(load_frames(args.source))
        sizes = sorted(sources)
        if args.size != "all":
            size = int(args.size) if args.size else sizes[-1]
            if size not in sources:
                parser.error(f"No source frame for {size}×{size} output.")
            sizes = [size]
        # A later GIF can exceed the palette limit even if the first fits.
        outputs = []
        for size in sizes:
            target = args.output
            if args.size == "all":
                target = target.with_name(f"{target.stem}_{size}{target.suffix}")
            if target.resolve() == args.source.resolve():
                parser.error("Choose a separate output file.")
            image = scale(sources[size], size, args.alpha_cutoff, args.windows)
            outputs.append((target, size, encode(image, target.suffix.lower())))
        for target, size, data in outputs:
            target.write_bytes(data)
            print(f"{target} ({size}×{size})")
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
