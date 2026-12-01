#!/usr/bin/env python3
"""Independently inspect the generated PDF and render review pages.

Requires pypdf, pypdfium2 and Pillow. Results are recorded separately from the
builder, so successful source conversion is not mistaken for a valid artifact.
"""
from pathlib import Path
import hashlib
import json

from pypdf import PdfReader
import pypdfium2 as pdfium
from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
PDF = HERE.parent / 'simworld-developer-reference.pdf'
PREVIEWS = HERE / 'previews'


def outlines(items):
    result = []
    for item in items:
        if isinstance(item, list):
            result.extend(outlines(item))
        else:
            result.append(item.title)
    return result


def main():
    reader = PdfReader(PDF)
    assert not reader.is_encrypted
    texts = [page.extract_text() or '' for page in reader.pages]
    assert all(len(text.strip()) > 35 for text in texts), 'Empty or near-empty page'
    titles = outlines(reader.outline)
    assert len(titles) >= 100, len(titles)
    joined = '\n'.join(texts)
    for name in ('World.query', 'PathFinder.find', 'Brain', 'EditorSession', 'EntityAllocator',
                 'world_from_dict', 'GoToBrain', 'SetSystemOrder', 'ComponentSchema'):
        assert name in joined, name
    assert '\ufffd' not in joined and '\u25a0' not in joined, 'Replacement/missing-glyph text'
    inventory = json.loads((HERE / 'api-inventory.json').read_text())
    for source, expected in inventory['source_hashes'].items():
        assert hashlib.sha256((HERE.parents[1] / source).read_bytes()).hexdigest() == expected, source
    doc = pdfium.PdfDocument(PDF)
    outside = []
    total_chars = 0
    for number in range(len(doc)):
        page = doc[number]
        width, height = page.get_size()
        text = page.get_textpage()
        total_chars += text.count_chars()
        for i in range(text.count_chars()):
            left, bottom, right, top = text.get_charbox(i)
            if left < -1 or right > width+1 or bottom < -1 or top > height+1:
                outside.append({'page': number+1, 'character': i, 'box': [left,bottom,right,top]})
        text.close()
        page.close()
    assert not outside, outside[:10]
    PREVIEWS.mkdir(exist_ok=True)
    # Review representative narrative, code, tables and API pages.
    chosen = sorted(set([0, 1, 6, 12, 20, 28, len(doc)//2, len(doc)-10, len(doc)-1]))
    chosen = [n for n in chosen if 0 <= n < len(doc)]
    thumb_w, thumb_h = 250, 380
    sheet = Image.new('RGB', (thumb_w*3, thumb_h*((len(chosen)+2)//3)), '#E2E8EC')
    draw = ImageDraw.Draw(sheet)
    for index, number in enumerate(chosen):
        page = doc[number]
        image = page.render(scale=1.4).to_pil()
        image.save(PREVIEWS / f'page-{number+1:03d}.png')
        image.thumbnail((230,345))
        x, y = (index%3)*thumb_w+10, (index//3)*thumb_h+23
        sheet.paste(image, (x,y))
        draw.text((x,y-17), f'Page {number+1}', fill='#172B3A')
        page.close()
    sheet.save(PREVIEWS / 'contact-sheet.png')
    report = {'pdf': str(PDF.relative_to(HERE.parents[1])),
              'sha256': hashlib.sha256(PDF.read_bytes()).hexdigest(),
              'bytes': PDF.stat().st_size, 'pages': len(doc), 'bookmarks': len(titles),
              'extracted_characters': total_chars, 'outside_page_boxes': outside,
              'source_hashes_match': True, 'required_interfaces_found': True,
              'example_count': len(json.loads((HERE / 'example-verification.json').read_text())),
              'all_examples_passed': all(r['passed'] for r in json.loads((HERE / 'example-verification.json').read_text())),
              'preview_pages': [n+1 for n in chosen], 'api_counts': inventory['counts']}
    (HERE / 'pdf-verification.json').write_text(json.dumps(report, indent=2) + '\n')
    doc.close()
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
