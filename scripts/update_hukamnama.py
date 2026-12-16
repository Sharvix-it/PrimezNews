"""Publish the official SGPC reading only when today's two official views agree."""
import argparse
import json
import re
from datetime import date, datetime
from html import unescape
from pathlib import Path
from unicodedata import normalize
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

STRUCTURED = 'https://hs.sgpc.net/'
MONTHS = 'jan feb mar apr may jun jul aug sep oct nov dec'.split()
DIGITS = str.maketrans('੦੧੨੩੪੫੬੭੮੯', '0123456789')
DESTINATION = Path(__file__).resolve().parents[1] / 'data' / 'hukamnama.json'
CLOSING = re.compile(r'॥(?:[੦-੯]+॥)+$')


def text(value):
    return ' '.join(normalize('NFC', unescape(re.sub(r'<[^>]*>', ' ', value))).split())


def dated_url(day):
    return f'https://sgpc.net/{day.day:02d}-{MONTHS[day.month - 1]}-{day.year}/'


def parse_archive(source_html, day):
    title = re.search(r'<title\b[^>]*>(.*?)</title>', source_html, re.I | re.S)
    expected = f'{day.day:02d}-{MONTHS[day.month - 1]}-{day.year}'
    if not title or not text(title[1]).lower().startswith(expected + ' '):
        raise ValueError('SGPC archive title does not match expected date')
    article = re.search(r'<article\b[^>]*>(.*?)</article>', source_html, re.I | re.S)
    if not article:
        raise ValueError('SGPC archive article not found')
    paragraph = re.search(r'<p\b[^>]*>(.*?)</p>', article[1], re.I | re.S)
    if not paragraph:
        raise ValueError('SGPC archive reading not found')
    angles = {int(n.translate(DIGITS)) for n in re.findall(
        r'(?:ਅੰਗ|Ang)\s*[:：]\s*([0-9੦-੯]+)', text(article[1]), re.I)}
    if len(angles) != 1:
        raise ValueError('SGPC archive is missing a consistent Ang')
    parts = [text(p) for p in re.split(r'<br\s*/?>', paragraph[1], flags=re.I)]
    # Remove only the separate date/Ang caption, never text in the verses.
    parts = [p for p in parts if p and not re.search(r'\(ਅੰਗ\s*[:：]', p)]
    return angles.pop(), ' '.join(parts)


def build_entry(structured_html, archive_html, today):
    blocks = re.findall(
        r'<script\b[^>]*\bid=["\x27]hukamnamaPdfData["\x27][^>]*>(.*?)</script>',
        structured_html, flags=re.I | re.S)
    if len(blocks) != 1:
        raise ValueError('Expected one SGPC structured reading')
    data = json.loads(blocks[0])
    if data['date'] != today.isoformat():
        raise ValueError('SGPC structured reading is from a different date')
    ang = int(str(data['ang']).translate(DIGITS))
    headings = [text(data[k]) for k in ('gheading1', 'gheading2')]
    body = text(data['ghukamnama'])
    if not 1 <= ang <= 1430 or not headings[0] or not CLOSING.search(body):
        raise ValueError('Invalid SGPC Ang, opening heading or closing verse')
    if any(not re.search(r'[\u0a00-\u0a7f]', part) for part in [p for p in headings if p] + [body]):
        raise ValueError('Non-Gurmukhi reading')
    archive_ang, archive_text = parse_archive(archive_html, today)
    official_text = ' '.join([p for p in headings if p] + [body])
    if archive_ang != ang or archive_text != official_text:
        raise ValueError('SGPC structured and dated readings do not fully agree')
    verses = re.split(r'(?<=॥)\s+(?!ਰਹਾਉ\s*॥)', body)
    if len(verses) < 2 or len(verses) > 200 or ' '.join(verses) != body:
        raise ValueError('Invalid SGPC verse formatting')
    return {'date': today.isoformat(), 'ang': ang, 'heading': headings[0],
            'source': dated_url(today), 'lines': [p for p in headings if p] + verses}


def fetch(url):
    request = Request(url, headers={'User-Agent': 'PrimezNews/1.0', 'Cache-Control': 'no-cache'})
    with urlopen(request, timeout=25) as response:
        return response.read().decode('utf-8')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--dry-run', action='store_true', help='Verify and print without touching site data.')
    args = parser.parse_args()
    today = datetime.now(ZoneInfo('Asia/Kolkata')).date()
    entry = build_entry(fetch(STRUCTURED), fetch(dated_url(today)), today)
    previous = json.loads(DESTINATION.read_text(encoding='utf-8')) if DESTINATION.exists() else {}
    if previous.get('date', '') > entry['date']:
        raise ValueError('Refusing to overwrite a newer reading')
    if previous.get('date') == entry['date'] and previous.get('lines') == entry['lines']:
        for field in ('meanings', 'punjabi_meanings'):
            if field in previous:
                entry[field] = previous[field]
    output = json.dumps(entry, ensure_ascii=False, indent=2) + '\n'
    if args.dry_run:
        print(output, end='')
        return
    DESTINATION.write_text(output, encoding='utf-8')
    print(f"Verified SGPC Hukamnama for {today}, Ang {entry['ang']}.")


if __name__ == '__main__':
    main()
