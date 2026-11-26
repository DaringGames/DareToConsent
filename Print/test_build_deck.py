import argparse
from io import BytesIO
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from PIL import Image
from pypdf import PdfReader
from pypdf.generic import ContentStream

import build_deck


class DeckFixtureTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        cls.root = Path(cls.temporary.name)
        cls.cards = cls.root / "Cards"
        cls.menu = cls.root / "Menu"
        cls.tags = {}
        faces = [
            cls.menu / "DareMenuFront.png",
            cls.menu / "DareMenuBack.png",
            cls.cards / "Text Cards" / "Dedication.png",
            cls.cards / "Text Cards" / "Instructions.png",
            cls.root / "Dedication-override.png",
            cls.root / "Instructions-override.png",
        ]
        for color in build_deck.COLORS:
            for folder in (*build_deck.FRONTS, build_deck.BACKS):
                faces.append(cls.cards / "Consent Cards" / folder / f"{color}.png")
        for index, path in enumerate(faces, 1):
            tag = (index, index * 2, index * 3)
            path.parent.mkdir(parents=True, exist_ok=True)
            Image.new("RGB", (10, 14), tag).save(path)
            cls.tags[path] = tag

    @classmethod
    def tearDownClass(cls):
        cls.temporary.cleanup()

    def build(self, mode, flip="long-edge", extra=()):
        output = self.root / f"{mode}-{flip}.pdf"
        subprocess.run(
            [sys.executable, "-B", str(Path(build_deck.__file__)), str(output),
             "--cards-dir", str(self.cards), "--menu-dir", str(self.menu),
             "--mode", mode, "--flip", flip, "--layout", "legacy",
             "--minimum-ppi", "0", *extra],
            check=True, capture_output=True, text=True, timeout=60,
        )
        return PdfReader(BytesIO(output.read_bytes()))

    def image_calls(self, page, reader):
        images = page["/Resources"]["/XObject"]
        matrix = None
        calls = []
        for operands, operator in ContentStream(page.get_contents(), reader).operations:
            if operator == b"cm":
                matrix = tuple(float(value) for value in operands)
            if operator == b"Do":
                image = images[operands[0]].get_object()
                calls.append((tuple(image.get_data()[:3]), matrix))
        return calls

    def test_home_has_six_full_duplex_sheets_and_text_card_first(self):
        text_front = self.tags[self.cards / "Text Cards" / "Dedication.png"]
        text_back = self.tags[self.cards / "Text Cards" / "Instructions.png"]
        menu_front = self.tags[self.menu / "DareMenuFront.png"]
        for flip in ("long-edge", "short-edge"):
            with self.subTest(flip=flip):
                reader = self.build("home", flip)
                self.assertEqual(len(reader.pages), 12)
                self.assertIn("54-card", reader.metadata.title)
                first = self.image_calls(reader.pages[0], reader)
                self.assertEqual([call[0] for call in first[:3]],
                                 [text_front, menu_front, menu_front])
                first_back = self.image_calls(reader.pages[1], reader)[0]
                self.assertEqual(first_back[0], text_back)
                expected_back = (396, 522) if flip == "long-edge" else (36, 18)
                self.assertEqual(first_back[1][4:], expected_back)
                for page_index, page in enumerate(reader.pages):
                    self.assertEqual(tuple(float(v) for v in page.mediabox),
                                     (0, 0, 612, 792))
                    calls = self.image_calls(page, reader)
                    self.assertEqual(len(calls), 9)
                    for index, (_, matrix) in enumerate(calls):
                        row, col = divmod(index, 3)
                        if page_index % 2:
                            if flip == "long-edge":
                                col = 2 - col
                            else:
                                row = 2 - row
                        self.assertEqual(matrix, (180, 0, 0, 252,
                                                  36 + col * 180,
                                                  18 + (2 - row) * 252))

    def test_professional_stream_keeps_55_cards_and_explicit_text_overrides(self):
        dedication = self.root / "Dedication-override.png"
        instructions = self.root / "Instructions-override.png"
        reader = self.build("stream", extra=("--dedication", str(dedication),
                                            "--instructions", str(instructions)))
        self.assertEqual(len(reader.pages), 110)
        self.assertIn("55-card", reader.metadata.title)
        menu_front = self.tags[self.menu / "DareMenuFront.png"]
        menu_back = self.tags[self.menu / "DareMenuBack.png"]
        tags = []
        for page in reader.pages:
            self.assertEqual(tuple(float(v) for v in page.mediabox), (0, 0, 180, 252))
            calls = self.image_calls(page, reader)
            self.assertEqual(len(calls), 1)
            self.assertEqual(calls[0][1], (180, 0, 0, 252, 0, 0))
            tags.append(calls[0][0])
        self.assertEqual(tags[:6], [menu_front, menu_back] * 3)
        self.assertEqual(tags[-2:], [self.tags[dedication], self.tags[instructions]])

    def test_contrast_layout_preserves_sets_and_matching_duplex_backs(self):
        from contrast_layout import optimize, EDGES
        args = argparse.Namespace(mode='home', cards_dir=self.cards, menu_dir=self.menu,
                                  overrides={}, dedication=None, instructions=None)
        deck = build_deck.deck_for(args)
        arranged, report = optimize(deck, build_deck.COLORS)
        self.assertEqual(sorted(map(str,arranged)),sorted(map(str,deck)))
        self.assertEqual(arranged[0],deck[0])
        self.assertEqual(report['optimized']['consent_same_color_adjacent_edges'],0)
        pages={}
        for page,sheet in enumerate(report['sheets']):
            for entry in sheet:
                if entry['pose'] is not None:
                    pages.setdefault(entry['color'],set()).add(page)
        self.assertEqual(len(pages),17)
        self.assertTrue(all(len(v)==1 for v in pages.values()))
        reader=self.build('home',extra=('--layout','contrast'))
        self.assertEqual(len(reader.pages),12)
        for sheet in range(6):
            fronts=self.image_calls(reader.pages[sheet*2],reader)
            backs=self.image_calls(reader.pages[sheet*2+1],reader)
            for slot,card in enumerate(arranged[sheet*9:sheet*9+9]):
                self.assertEqual(fronts[slot][0],self.tags[card.front])
                self.assertEqual(backs[slot][0],self.tags[card.back])
                self.assertEqual(fronts[slot][1][4]+backs[slot][1][4],432)
                self.assertEqual(fronts[slot][1][5],backs[slot][1][5])

    def test_bleed_deck_keeps_55_cards_and_uses_published_bleed_text(self):
        args = argparse.Namespace(mode="bleed", cards_dir=self.cards,
                                  menu_dir=self.menu, overrides={},
                                  dedication=None, instructions=None)
        cards = build_deck.deck_for(args)
        self.assertEqual(len(cards), 55)
        self.assertEqual(cards[:3], [build_deck.Card(
            self.menu / "DareMenuFront-bleed.png",
            self.menu / "DareMenuBack-bleed.png")] * 3)
        self.assertEqual(cards[-1], build_deck.Card(
            self.cards / "Text Cards - Full Bleed" / "Dedication.png",
            self.cards / "Text Cards - Full Bleed" / "Instructions.png"))


if __name__ == "__main__":
    unittest.main()
