#!/usr/bin/env python3
"""Build a resumable, pronunciation-marked Istanbul narration queue (no network).
The pronunciation queue supplies the verified source text and section cuts to Tiny Voca.
Its name/format is retained for compatibility with the original narration queue.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import re
from pathlib import Path
from content_model import ContentTree, ROOT

CONFIG = ROOT / 'docs/content/TURKEY_ISTANBUL_SOUND_PRONUNCIATION.json'
WORD = re.compile(r'[А-Яа-яЁё]+(?:-[А-Яа-яЁё]+)*')
ACUTE = '\u0301'
VOWELS = set('аеёиоуыэюяАЕЁИОУЫЭЮЯ')


def canonical(s: str) -> str:
    """Compare lexical identity; only accents and е/ё may differ."""
    return s.replace(ACUTE, '').replace('ё', 'е').replace('Ё', 'Е')


def render_case(original: str, marked: str) -> str:
    assert canonical(original).casefold() == canonical(marked).casefold(), (original, marked)
    out = []
    i = 0
    for ch in marked:
        if ch == ACUTE:
            out.append(ch)
            continue
        out.append(ch.upper() if original[i].isupper() else ch)
        i += 1
    assert i == len(original)
    return ''.join(out)


def mark_text(track, config: dict) -> tuple[str, int]:
    text = track.text
    words = config['global_words'].copy()
    replacements = config['per_track'].get(track.id, {})
    # Multi-word context overrides first; then exact, case-preserving word lookup.
    for key, value in sorted(replacements.items(), key=lambda x: -len(x[0])):
        if ' ' in key:
            pattern = re.compile(r'(?<![\w-])' + re.escape(key) + r'(?![\w-])', flags=re.I)
            text, n = pattern.subn(lambda m: render_case(m.group(), value), text)
            if n != 1:
                raise ValueError(f'{track.id}: ambiguous/missing context {key!r} ({n})')
        else:
            words[key] = value
    text = WORD.sub(lambda m: render_case(m.group(), words[m.group().casefold()])
                    if m.group().casefold() in words else m.group(), text)
    assert canonical(text) == canonical(track.text), track.id
    # Every explicit acute must follow a Cyrillic vowel.
    assert all(i > 0 and text[i-1] in VOWELS for i,ch in enumerate(text) if ch == ACUTE)
    return text, text.count(ACUTE)


def nwords(s: str) -> int:
    return len(s.split())


def split_text(text: str, max_words=46) -> list[str]:
    """Group natural sentence boundaries, break very long sentences at clauses."""
    text = re.sub(r'\s+', ' ', text.strip())
    sentences = re.split(r'(?<=[.!?])\s+', text)
    chunks, current = [], ''
    for sentence in sentences:
        sub = [sentence] if nwords(sentence) <= max_words else re.split(r'(?<=[,;:])\s+|(?<=—)\s+', sentence)
        for unit in sub:
            if not unit:
                continue
            if nwords(unit)>max_words:
                raise ValueError(f'Long clause requires editorial split: {unit}')
            candidate = ' '.join(x for x in [current,unit] if x)
            if current and nwords(candidate) > max_words:
                chunks.append(current)
                current = unit
            else:
                current = candidate
    if current:
        chunks.append(current)
    # Avoid tiny standalone tails when they can be joined without bloating preceding section.
    if len(chunks)>1 and nwords(chunks[-1])<10 and nwords(chunks[-2]+' '+chunks[-1])<=max_words+7:
        chunks[-2:] = [chunks[-2]+' '+chunks[-1]]
    assert ' '.join(chunks) == text
    return chunks


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--out', type=Path, required=True)
    args = p.parse_args()
    config = json.loads(CONFIG.read_text())
    tree = ContentTree()
    assert tree.catalog['content_revision'] == config['content_revision']
    tracks = [t for t in tree.audio_tracks() if t.package_id.startswith('turkey-')]
    assert len(tracks)==118
    output = []
    for track in tracks:
        marked, accents = mark_text(track, config)
        parts = split_text(marked)
        sections = []
        for i,text in enumerate(parts, start=1):
            # Small natural lead-in and tail; duration based on 125 wpm + pause.
            seconds = round(max(4.0, nwords(text)*60/125 + 1.0),1)
            sections.append({'section':i, 'seconds':seconds,
                             'transcript':[{'start':0.2,'end':round(seconds-0.5,1),'text':text}]})
        output.append({'track_id':track.id, 'package_id':track.package_id,
                       'source':track.source.relative_to(ROOT).as_posix(),
                       'audio':track.output.relative_to(ROOT).as_posix(),
                       'source_sha256':track.text_sha256,
                       'marked_text_sha256':hashlib.sha256(marked.encode()).hexdigest(),
                       'words':nwords(track.text),'marked_accents':accents,
                       'status':'pending_audio_qa','sections':sections})
    result={'format':'atlas-sound-queue-v1','content_revision':config['content_revision'],
            'pronunciation_revision':config['revision'],'voice_label':config['voice_label'],
            'tracks':output}
    args.out.parent.mkdir(parents=True,exist_ok=True)
    args.out.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    sections=sum(len(t['sections']) for t in output)
    total_seconds=sum(s['seconds'] for t in output for s in t['sections'])
    print(f'PASS: {len(output)} tracks, {sections} sections, {sum(t["words"] for t in output)} words, '
          f'{sum(t["marked_accents"] for t in output)} accents, {total_seconds/60:.1f} minutes (planned).')


if __name__=='__main__':
    main()
