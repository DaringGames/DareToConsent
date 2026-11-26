#!/usr/bin/env python3
"""Fit an opaque RGB/gray PDF to an upload budget without reducing pixel dimensions.

Always start from the lossless master. Page drawing instructions and boxes stay
unchanged. Search for the highest common JPEG quality that fits, then spend the
remaining budget on individual quality upgrades. JPEG uses full-color 4:4:4.
"""
import argparse
from collections import Counter
from dataclasses import dataclass
import hashlib
import io
import json
import math
from pathlib import Path
import tempfile

import numpy as np
from PIL import Image, ImageFile, JpegImagePlugin
from pypdf import PdfReader, PdfWriter
from pypdf.generic import NameObject

from copy_verified import copy_verified


@dataclass
class Picture:
    obj: object
    raw: Path
    size: tuple
    mode: str
    original_data: bytes
    original_filter: object
    original_decode_parms: object
    rgb_sha256: str
    protected: bool


def digest(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def write_checksum(path, sha256):
    path = Path(path)
    path.with_name(path.name + '.sha256').write_text(sha256 + '  ' + path.name + '\n')


def images(document):
    """Unique image objects, including images nested inside Form XObjects."""
    found = {}
    visited = set()
    def walk(resources):
        if not resources:
            return
        resources = resources.get_object()
        xobjects = resources.get('/XObject', {})
        if hasattr(xobjects, 'get_object'):
            xobjects = xobjects.get_object()
        for ref in xobjects.values():
            obj = ref.get_object()
            identity = id(obj)
            if identity in visited:
                continue
            visited.add(identity)
            if obj.get('/Subtype') == '/Image':
                found[identity] = obj
            elif obj.get('/Subtype') == '/Form':
                walk(obj.get('/Resources'))
    for page in document.pages:
        walk(page.get('/Resources'))
    return list(found.values())


def page_fingerprints(document):
    return [{'boxes': {name: list(map(float, getattr(page, name)))
                       for name in ('mediabox', 'cropbox', 'trimbox', 'bleedbox', 'artbox')},
             'rotation': page.rotation,
             'drawing_sha256': hashlib.sha256(page.get_contents().get_data()
                                             if page.get_contents() else b'').hexdigest()}
            for page in document.pages]


def jpeg(picture, quality):
    im = Image.frombytes(picture.mode, picture.size, picture.raw.read_bytes())
    output = io.BytesIO()
    # High-quality 4:4:4 noise can exceed libjpeg's default two-byte/pixel
    # estimate when the optimized encoder writes to an in-memory stream.
    ImageFile.MAXBLOCK = max(ImageFile.MAXBLOCK, im.width * im.height * 4)
    im.save(output, 'JPEG', quality=quality, subsampling=0, optimize=True,
            progressive=False)
    return output.getvalue()


def compress(source, destination, maximum, target=None, protected_sources=(),
             minimum_quality=50, report_path=None):
    source, destination = Path(source), Path(destination)
    if source.resolve() == destination.resolve():
        raise ValueError('Use a separate output path; preserve the lossless master.')
    target = target if target is not None else maximum - max(1024, int(maximum * .001))
    if not 0 < target < maximum:
        raise ValueError('Require 0 < target bytes < maximum bytes.')
    if not 1 <= minimum_quality <= 100:
        raise ValueError('Minimum JPEG quality must be between 1 and 100.')
    original_sha = digest(source)
    if source.stat().st_size < maximum:
        sha = copy_verified(source, destination, original_sha)
        write_checksum(destination, sha)
        result = {'source_sha256': original_sha, 'output_sha256': sha,
                  'output_bytes': destination.stat().st_size,
                  'maximum_bytes': maximum, 'unchanged_original': True}
        if report_path:
            Path(report_path).write_text(json.dumps(result, indent=2) + '\n')
        return result

    protected_hashes = set()
    for path in protected_sources:
        with Image.open(path) as im:
            protected_hashes.add(hashlib.sha256(im.convert('RGB').tobytes()).hexdigest())

    with tempfile.TemporaryDirectory(prefix='dtc-upload-') as directory:
        work = Path(directory)
        reader = PdfReader(source)
        if reader.is_encrypted:
            raise ValueError('Encrypted PDFs are not supported.')
        before_pages = page_fingerprints(reader)
        writer = PdfWriter()
        writer.clone_document_from_reader(reader)
        pictures = []
        for index, obj in enumerate(images(writer)):
            filters = str(obj.get('/Filter', ''))
            if 'DCTDecode' in filters or 'JPXDecode' in filters:
                raise ValueError('Input already has lossy images; use the lossless master.')
            mode = {'/DeviceRGB': 'RGB', '/DeviceGray': 'L'}.get(str(obj.get('/ColorSpace')))
            if (not mode or obj.get('/BitsPerComponent') != 8 or
                    obj.get('/SMask') or obj.get('/Mask') or obj.get('/Decode')):
                raise ValueError('Only opaque 8-bit DeviceRGB/DeviceGray images are supported.')
            size = (int(obj['/Width']), int(obj['/Height']))
            data = obj.get_data()
            if len(data) != size[0] * size[1] * len(mode):
                raise ValueError('Decoded image byte length does not match its dimensions.')
            raw = work / f'{index}.raw'
            raw.write_bytes(data)
            sha = hashlib.sha256(data).hexdigest()
            pictures.append(Picture(obj, raw, size, mode, obj._data,
                                    obj.get('/Filter'), obj.get('/DecodeParms'), sha,
                                    sha in protected_hashes))
            obj.decoded_self = None
            del data
        if not pictures:
            raise ValueError('No images found to compress.')
        missing = protected_hashes - {p.rgb_sha256 for p in pictures}
        if missing:
            raise ValueError('A requested lossless source image is absent from the PDF.')
        print(f'Prepared {len(pictures)} unique images; '
              f'{sum(p.protected for p in pictures)} protected losslessly.', flush=True)

        # Measure the real container overhead without copying full image payloads.
        for p in pictures:
            p.obj._data = b''
        empty = work / 'container.pdf'
        writer.write(empty)
        # Stream length fields grow by a few digits when payloads are restored.
        overhead = empty.stat().st_size + max(1024, len(pictures) * 32)
        for p in pictures:
            p.obj._data = p.original_data
        payload_budget = target - overhead
        sizes = {}
        def measure(quality):
            if quality not in sizes:
                row = []
                for i, p in enumerate(pictures):
                    row.append(len(p.original_data) if p.protected else
                               min(len(p.original_data), len(jpeg(p, quality))))
                    if (i + 1) % 12 == 0:
                        print(f'Quality {quality}: measured {i + 1}/{len(pictures)}', flush=True)
                sizes[quality] = row
                print(f'Quality {quality}: {(sum(row) + overhead) / 1e6:.3f} MB', flush=True)
            return sum(sizes[quality])

        if measure(minimum_quality) > payload_budget:
            raise ValueError('Budget cannot fit at the selected minimum quality without '
                             'downsampling. No output was published.')
        low, high = minimum_quality, 100
        while low < high:
            middle = (low + high + 1) // 2
            if measure(middle) <= payload_budget:
                low = middle
            else:
                high = middle - 1
        common_quality = low
        measure(common_quality)
        qualities = [None if p.protected or sizes[low][i] == len(p.original_data)
                     else low for i, p in enumerate(pictures)]
        chosen_sizes = list(sizes[low])
        spare = payload_budget - sum(chosen_sizes)

        # Spend unused bytes on better encodings, never on padding. Upgrade all
        # feasible images one quality step at a time; quality100 can be upgraded
        # to the exact original Flate payload if sufficient space remains.
        while True:
            options = []
            for i, p in enumerate(pictures):
                q = qualities[i]
                if q is None:
                    continue
                next_q = q + 1 if q < 100 else None
                n = len(p.original_data) if next_q is None else min(
                    len(p.original_data), len(jpeg(p, next_q)))
                if n == len(p.original_data):
                    next_q = None
                options.append((n - chosen_sizes[i], i, next_q, n))
            changed = False
            for extra, i, next_q, n in sorted(options):
                if extra <= spare:
                    qualities[i] = next_q
                    chosen_sizes[i] = n
                    spare -= extra
                    changed = True
            if not changed:
                break
        print('Selected qualities:', dict(Counter(str(q) for q in qualities)), flush=True)

        selections = []
        for i, (p, quality) in enumerate(zip(pictures, qualities)):
            if quality is not None:
                p.obj._data = jpeg(p, quality)
                p.obj[NameObject('/Filter')] = NameObject('/DCTDecode')
                p.obj.pop('/DecodeParms', None)
                p.obj.decoded_self = None
            selections.append({'image': i, 'dimensions': list(p.size),
                               'quality': quality, 'lossless': quality is None,
                               'explicitly_protected': p.protected,
                               'original_pixel_sha256': p.rgb_sha256})
        encoded = work / 'upload.pdf'
        writer.write(encoded)
        if encoded.stat().st_size >= maximum:
            raise ValueError('Written PDF exceeds the hard upload cap; no output published.')
        if encoded.stat().st_size > target:
            raise ValueError('Container overhead exceeded reserved space; no output published.')

        final = PdfReader(encoded)
        if page_fingerprints(final) != before_pages:
            raise ValueError('Page geometry or drawing instructions changed.')
        final_images = images(final)
        if len(final_images) != len(pictures):
            raise ValueError('Unique image count changed.')
        for p, obj, item in zip(pictures, final_images, selections):
            if (int(obj['/Width']), int(obj['/Height'])) != p.size:
                raise ValueError('Image pixel dimensions changed.')
            if item['lossless']:
                if hashlib.sha256(obj.get_data()).hexdigest() != p.rgb_sha256:
                    raise ValueError('Lossless-protected image changed.')
                item['rgb_mae'] = 0.0
                item['rgb_psnr_db'] = None
            else:
                with Image.open(io.BytesIO(obj._data)) as im:
                    if im.size != p.size or (p.mode == 'RGB' and
                                             JpegImagePlugin.get_sampling(im) != 0):
                        raise ValueError('JPEG dimensions or full-color sampling changed.')
                    actual = np.asarray(im.convert(p.mode), dtype=np.float32)
                expected = np.frombuffer(p.raw.read_bytes(), dtype=np.uint8).reshape(actual.shape)
                difference = actual - expected
                mse = float(np.mean(difference * difference))
                item['rgb_mae'] = float(np.mean(np.abs(difference)))
                item['rgb_psnr_db'] = 10 * math.log10(255 ** 2 / mse) if mse else None
            obj.decoded_self = None
        if digest(source) != original_sha:
            raise ValueError('The source master changed during compression.')
        output_sha = copy_verified(encoded, destination)
        write_checksum(destination, output_sha)
        result = {'source_sha256': original_sha, 'source_bytes': source.stat().st_size,
                  'output_sha256': output_sha, 'output_bytes': destination.stat().st_size,
                  'maximum_bytes': maximum, 'target_bytes': target,
                  'fill_fraction': destination.stat().st_size / maximum,
                  'common_jpeg_quality': common_quality,
                  'jpeg_subsampling': '4:4:4', 'pixel_dimensions_unchanged': True,
                  'page_boxes_and_drawing_streams_unchanged': True,
                  'pages': len(final.pages), 'unique_images': len(pictures),
                  'lossless_images': sum(q is None for q in qualities),
                  'images': selections}
        if report_path:
            Path(report_path).write_text(json.dumps(result, indent=2) + '\n')
        print(f'Verified {result["output_bytes"] / 1e6:.3f} MB output; '
              'original pixel dimensions and print geometry retained.', flush=True)
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--max-bytes', type=int, required=True)
    parser.add_argument('--target-bytes', type=int)
    parser.add_argument('--minimum-quality', type=int, default=50)
    parser.add_argument('--keep-lossless', type=Path, action='append', default=[],
                        help='PNG whose matching embedded image must remain pixel-exact')
    parser.add_argument('--report', type=Path)
    args = parser.parse_args()
    try:
        compress(args.source, args.output, args.max_bytes, args.target_bytes,
                 args.keep_lossless, args.minimum_quality, args.report)
    except (ValueError, OSError) as error:
        parser.exit(1, f'{error}\n')


if __name__ == '__main__':
    main()
