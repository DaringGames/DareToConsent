#!/usr/bin/env python3
"""Verify every home PDF placement and its full decoded image pixels."""
import argparse
import hashlib
import json
from pathlib import Path

from PIL import Image
from pypdf import PdfReader
from pypdf.generic import ContentStream

import build_deck


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('pdf',type=Path)
    p.add_argument('--layout-report',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    args=p.parse_args()
    root=Path(__file__).resolve().parents[1]
    settings=argparse.Namespace(mode='home',cards_dir=root/'Cards',
        menu_dir=root/'Cards/Dare Menu Cards',overrides={},dedication=None,instructions=None)
    original=build_deck.deck_for(settings)
    layout=json.loads(args.layout_report.read_text())
    ids=[e['id'] for sheet in layout['sheets'] for e in sheet]
    assert sorted(ids)==list(range(54)), 'Layout loses or duplicates cards'
    deck=[original[i] for i in ids]
    reader=PdfReader(args.pdf)
    assert len(reader.pages)==12
    source_hashes={}
    decoded_hashes={}
    checks=0
    for page_number,page in enumerate(reader.pages):
        assert list(map(float,page.mediabox))==[0,0,612,792]
        matrix=None;slot=0
        sheet=page_number//2;back=page_number%2
        for operands,operator in ContentStream(page.get_contents(),reader).operations:
            if operator==b'cm':matrix=tuple(map(float,operands))
            if operator!=b'Do':continue
            card=deck[sheet*9+slot]
            path=card.back if back else card.front
            row,col=divmod(slot,3)
            if back:col=2-col
            assert matrix==(180,0,0,252,36+col*180,18+(2-row)*252)
            obj=page['/Resources']['/XObject'][operands[0]].get_object()
            assert (int(obj['/Width']),int(obj['/Height']))==(2000,2800)
            identity=obj.indirect_reference.idnum
            if path not in source_hashes:
                with Image.open(path) as im:
                    source_hashes[path]=hashlib.sha256(im.convert('RGB').tobytes()).hexdigest()
            if identity not in decoded_hashes:
                decoded_hashes[identity]=hashlib.sha256(obj.get_data()).hexdigest()
            assert decoded_hashes[identity]==source_hashes[path], f'Changed image pixels: {path}'
            slot+=1;checks+=1
        assert slot==9
        print('Verified page',page_number+1,flush=True)
    sha=hashlib.file_digest(args.pdf.open('rb'),'sha256').hexdigest()
    record={'pdf':str(args.pdf.resolve()),'sha256':sha,'pages':12,'cards':54,
            'placements_verified':checks,'unique_full_resolution_images':len(decoded_hashes),
            'all_image_pixels_match_png_sources':True,'output_ppi':800,
            'card_size_inches':[2.5,3.5],'paper_inches':[8.5,11],
            'duplex':'long edge; backs mirrored horizontally',
            'same_color_consent_adjacencies':layout['optimized']['consent_same_color_adjacent_edges'],
            'all_17_triplets_on_single_sheets':all(len({sheet for sheet,entries in enumerate(layout['sheets'])
                if any(e['color']==c for e in entries)})==1 for c in build_deck.COLORS)}
    args.output.write_text(json.dumps(record,indent=2)+'\n')
    print(json.dumps(record,indent=2))


if __name__=='__main__':main()
