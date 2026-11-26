"""Upload-budget checks: preserve layout, protected text and original masters."""
import hashlib
from pathlib import Path
import tempfile
import unittest

import numpy as np
from PIL import Image, ImageDraw
from reportlab import rl_config
from reportlab.pdfgen.canvas import Canvas

from compress_pdf import compress


class CompressionTests(unittest.TestCase):
    def fixture(self, work):
        rng = np.random.default_rng(17)
        files = []
        for i in range(2):
            p = work / f'art{i}.png'
            Image.fromarray(rng.integers(0, 256, (384, 256, 3), dtype=np.uint8)).save(p)
            files.append(p)
        title = work / 'text.png'
        im = Image.new('RGB', (256, 384), '#fff1ee')
        ImageDraw.Draw(im).text((20, 40), 'Keep this text exact', fill='black')
        im.save(title)
        files.append(title)
        source = work / 'master.pdf'
        rl_config.useA85 = False
        pdf = Canvas(str(source), pagesize=(612, 792))
        for paths in ((files[0], title), (files[1], files[0])):
            for i, path in enumerate(paths):
                pdf.drawImage(str(path), 36 + i * 180, 270, width=180, height=252)
            pdf.line(36, 0, 36, 792)
            pdf.showPage()
        pdf.save()
        return source, title

    def test_budget_geometry_text_and_reuse(self):
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            source, title = self.fixture(work)
            before = hashlib.sha256(source.read_bytes()).hexdigest()
            result = compress(source, work / 'upload.pdf', 310000, 300000,
                              [title], minimum_quality=30)
            self.assertLess(result['output_bytes'], 310000)
            self.assertGreater(result['output_bytes'], 279000)
            self.assertEqual(result['pages'], 2)
            self.assertEqual(result['unique_images'], 3)
            self.assertTrue(result['pixel_dimensions_unchanged'])
            self.assertTrue(result['page_boxes_and_drawing_streams_unchanged'])
            protected = [i for i in result['images'] if i['explicitly_protected']]
            self.assertEqual(len(protected), 1)
            self.assertTrue(protected[0]['lossless'])
            self.assertEqual(protected[0]['rgb_mae'], 0)
            self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(), before)
            self.assertEqual((work / 'upload.pdf.sha256').read_text().split()[0],
                             result['output_sha256'])

    def test_under_limit_is_copied_without_recompression(self):
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            source, _ = self.fixture(work)
            result = compress(source, work / 'copy.pdf', source.stat().st_size + 1000)
            self.assertTrue(result['unchanged_original'])
            self.assertEqual(source.read_bytes(), (work / 'copy.pdf').read_bytes())

    def test_master_cannot_be_overwritten(self):
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            source, _ = self.fixture(work)
            before = source.read_bytes()
            with self.assertRaisesRegex(ValueError, 'separate output'):
                compress(source, source, 100000)
            self.assertEqual(source.read_bytes(), before)


if __name__ == '__main__':
    unittest.main()
