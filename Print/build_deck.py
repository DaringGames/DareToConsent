#!/usr/bin/env python3
"""Build a 54-card home deck or a 55-card professional cardstream."""

import argparse
from dataclasses import dataclass
from pathlib import Path
import tempfile

from PIL import Image
from reportlab import rl_config
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen.canvas import Canvas

from copy_verified import copy_verified as write_output

REDESIGN = Path(__file__).resolve().parents[1]
COLORS = (
    "Black", "Blue", "Brown", "DkBlue", "DkGreen", "DkRed", "Green",
    "Grey", "Lavender", "LtBlue", "Orange", "Pink", "Purple", "Red",
    "Silver", "White", "Yellow",
)
FRONTS = ("Yes Please Cards", "No Thanks Cards", "Heck Yes Cards")
BACKS = "Card Backs (3 of each)"
TRIM = (180, 252)
BLEED = 96 * 72 / 800
BLEED_SIZE = (TRIM[0] + 2 * BLEED, TRIM[1] + 2 * BLEED)
# Measured from pages 5–16 of Cards/Homeprinting.pdf (280 ppi rasters).
# The trim grid begins at raster pixel (140, 70) from the top left.
COLUMNS = ROWS = 3
HOME_LEFT, HOME_BOTTOM = 36, 18
HOME_MARK_WIDTH = 6 * 72 / 280
CARDS_PER_SHEET = COLUMNS * ROWS


@dataclass(frozen=True)
class Card:
    front: Path
    back: Path


def options():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="Destination PDF")
    parser.add_argument("--mode", choices=("home", "stream", "bleed"), default="home")
    parser.add_argument("--flip", choices=("long-edge", "short-edge"), default="long-edge",
                        help="Duplex flip setting for Letter sheets")
    parser.add_argument("--layout", choices=("contrast", "legacy"), default="contrast",
                        help="Home layout: separate color triplets and maximize cut-edge contrast")
    parser.add_argument("--layout-report", type=Path,
                        help="Write measured home layout and contrast statistics as JSON")
    parser.add_argument("--minimum-ppi", type=float, default=600,
                        help="Reject exports below this sampling resolution at print size")
    parser.add_argument("--cards-dir", type=Path, default=REDESIGN / "Cards")
    parser.add_argument("--menu-dir", type=Path,
                        default=REDESIGN / "Cards" / "Dare Menu Cards")
    parser.add_argument("--dedication", type=Path,
                        help="Override the published dedication front for this print mode")
    parser.add_argument("--instructions", type=Path,
                        help="Override the published instructions back for this print mode")
    parser.add_argument("--consent-override", metavar="COLOR=DIR", action="append", default=[],
                        help="Use yes/no/heck/back trim or bleed proofs for a color")
    args = parser.parse_args()
    if args.mode != "home" and args.flip != "long-edge":
        parser.error("--flip applies only to --mode home")
    args.overrides = {}
    for spec in args.consent_override:
        color, separator, directory = spec.partition("=")
        if color not in COLORS or not separator or not directory or color in args.overrides:
            parser.error(f"invalid or repeated consent override: {spec}")
        args.overrides[color] = Path(directory)
    return args


def deck_for(args):
    bleed = args.mode == "bleed"
    tree = args.cards_dir / ("Consent Cards - Full Bleed" if bleed else "Consent Cards")
    menu_suffix = "-bleed" if bleed else ""
    menu = Card(args.menu_dir / f"DareMenuFront{menu_suffix}.png",
                args.menu_dir / f"DareMenuBack{menu_suffix}.png")
    text_tree = args.cards_dir / ("Text Cards - Full Bleed" if bleed else "Text Cards")
    text = Card(args.dedication or text_tree / "Dedication.png",
                args.instructions or text_tree / "Instructions.png")
    home = args.mode == "home"
    deck = [text, menu, menu] if home else [menu] * 3
    for color in COLORS:
        if color in args.overrides:
            folder = args.overrides[color]
            suffix = "bleed" if bleed else "trim"
            back = folder / f"back-{suffix}.png"
            fronts = [folder / f"{pose}-{suffix}.png" for pose in ("yes", "no", "heck")]
        else:
            filename = f"{color}.png"
            back = tree / BACKS / filename
            fronts = [tree / folder / filename for folder in FRONTS]
        deck.extend(Card(front, back) for front in fronts)
    if not home:
        deck.append(text)
    return deck


def validate_inputs(deck, bleed, minimum_ppi=600):
    errors = []
    for path in dict.fromkeys(face for card in deck for face in (card.front, card.back)):
        try:
            with Image.open(path) as image:
                width, height = image.size
                if bleed and image.size != (2192, 2992):
                    raise ValueError("expected 2192 × 2992 px for the current 96 px bleed")
                if not bleed and width * 7 != height * 5:
                    raise ValueError("expected a 5:7 trim image")
                inches = (2.74, 3.74) if bleed else (2.5, 3.5)
                ppi = min(width / inches[0], height / inches[1])
                if ppi + .01 < minimum_ppi:
                    raise ValueError(f"{ppi:.1f} output ppi is below {minimum_ppi:g}")
                if image.mode in ("RGBA", "LA") or "transparency" in image.info:
                    if image.convert("RGBA").getchannel("A").getextrema() != (255, 255):
                        raise ValueError("image has transparent pixels")
                image.load()
        except (OSError, ValueError) as error:
            errors.append(f"{path}: {error}")
    if errors:
        raise SystemExit("Cannot build deck:\n" + "\n".join(errors))


def draw_face(canvas, path, x, y, size):
    # Paths let ReportLab reuse images for repeated menu and consent backs.
    canvas.drawImage(str(path), x, y, width=size[0], height=size[1])


def cut_marks(canvas, left, bottom):
    right = left + COLUMNS * TRIM[0]
    top = bottom + ROWS * TRIM[1]
    canvas.setStrokeColorRGB(0, 0, 0)
    canvas.setLineWidth(HOME_MARK_WIDTH)
    for col in range(COLUMNS + 1):
        x = left + col * TRIM[0]
        canvas.line(x, 0, x, bottom)
        canvas.line(x, top, x, letter[1])
    for row in range(ROWS + 1):
        y = bottom + row * TRIM[1]
        canvas.line(0, y, left, y)
        canvas.line(right, y, letter[0], y)


def draw_home(canvas, deck, flip):
    left, bottom = HOME_LEFT, HOME_BOTTOM
    for start in range(0, len(deck), CARDS_PER_SHEET):
        sheet = deck[start:start + CARDS_PER_SHEET]
        for back in (False, True):
            for index, card in enumerate(sheet):
                row, col = divmod(index, COLUMNS)
                if back and flip == "long-edge":
                    col = COLUMNS - 1 - col
                if back and flip == "short-edge":
                    row = ROWS - 1 - row
                x = left + col * TRIM[0]
                y = bottom + (ROWS - 1 - row) * TRIM[1]
                draw_face(canvas, card.back if back else card.front, x, y, TRIM)
            cut_marks(canvas, left, bottom)
            canvas.showPage()


def draw_stream(canvas, deck, bleed):
    for card in deck:
        for face in (card.front, card.back):
            size = BLEED_SIZE if bleed else TRIM
            if bleed:
                canvas.setTrimBox((BLEED, BLEED, BLEED + TRIM[0], BLEED + TRIM[1]))
                canvas.setBleedBox((0, 0, *BLEED_SIZE))
            draw_face(canvas, face, 0, 0, size)
            canvas.showPage()


def main():
    args = options()
    deck = deck_for(args)
    assert len(deck) == (54 if args.mode == "home" else 55)
    validate_inputs(deck, args.mode == "bleed", args.minimum_ppi)
    if args.mode == "home" and args.layout == "contrast":
        from contrast_layout import optimize
        deck, report = optimize(deck, COLORS, args.layout_report, args.flip)
        print("Cut-edge contrast:", report["legacy"], "->", report["optimized"], flush=True)
    if args.output.suffix.lower() != ".pdf":
        raise SystemExit("Output must end in .pdf")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="dare-deck-") as directory:
        encoded = Path(directory) / "deck.pdf"
        size = {"home": letter, "stream": TRIM, "bleed": BLEED_SIZE}[args.mode]
        # Binary Flate image streams preserve source pixels with less storage.
        rl_config.useA85 = False
        canvas = Canvas(str(encoded), pagesize=size, pageCompression=1)
        canvas.setTitle(f"Dare to Consent — {len(deck)}-card deck")
        if args.mode == "home":
            draw_home(canvas, deck, args.flip)
        else:
            draw_stream(canvas, deck, args.mode == "bleed")
        canvas.save()
        write_output(encoded, args.output)
    print(f"Built {len(deck)} cards in {args.output}")


if __name__ == "__main__":
    main()
