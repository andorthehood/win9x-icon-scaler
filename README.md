# Win9x icon scaler

Reduce icons using the sampling and color rules of Windows 95 or Windows 98 Explorer. The CLI runs locally with Python and Pillow.

| Input | Output |
| --- | --- |
| 48×48 | 32×32 or 16×16 |
| 32×32 | 16×16 |

## Usage

```sh
python3 -m pip install -r requirements.txt
python3 scale.py game.ico game.png --windows 95 --size 32
python3 scale.py game.ico game.gif --windows 98 --size all
```

The default is Windows 95 and the largest available output. Use `--size all` to write every supported reduction with a size suffix. A 48×48 input produces `game_16.gif` and `game_32.gif`. A 32×32 input produces `game_16.gif`.

The input can be an ICO, PNG or GIF. For an ICO containing both source sizes, the scaler uses the 32×32 frame for 16×16 output and the 48×48 frame for 32×32 output. GIF output requires at most 256 colors including transparency. Use PNG for larger palettes.

## Rendering

For 48→32, the scaler works from the bottom of the bitmap using 16.16 fixed-point coordinates. It truncates the horizontal color contributions separately before combining rows. For 32→16, it averages a 2×2 block. For 48→16, it takes the bottom-right pixel of each 3×3 block.

For 48→32 and 32→16, Windows 98 repeats the second source row when computing the top output row. This can change the top edge of the icon.

Classic icons have a one-bit transparency mask. The default `--alpha-cutoff 128` treats alpha values from 128 through 255 as opaque. The scaler processes the mask separately from the color bitmap. Where the color bitmap inverts the background, the output preserves the appearance on a white Explorer folder.

## Verification

The output was verified against Windows 95 and Windows 98 Explorer running in emulators at 24-bit True Color with all icon colors enabled. The tests compare exact RGBA values against 71 captured reference images, including 54 from Windows 95 and 17 from Windows 98. The synthetic sources cover gradients, stripes, transparency and palette-based ICOs.

The original single-frame 48×48 Thunder Brigade icon also matched both emulators at 16×16 and 32×32, pixel for pixel on white. The repository fixtures are synthetic.

```sh
python3 -m unittest discover -s tests -v
```

The tests run offline. The reference PNGs are in `tests/fixtures/95` and `tests/fixtures/98`, with the corresponding inputs in `tests/fixtures/source`.
