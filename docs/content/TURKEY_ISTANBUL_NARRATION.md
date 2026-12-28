# Istanbul narration — local Tiny Voca

All 118 Turkey/Istanbul tracks are synthesized from the reviewed Atlas scripts,
not recordings taken from a training dataset. Egypt's published narration and
media are unchanged. The approved sample was generated using the Russian female
voice F from [egnch/tiny-voca-ru](https://huggingface.co/egnch/tiny-voca-ru).
The author lists Apache-2.0 for the model/code and MIT for the bundled ruaccent
stress data. See the [model card](https://huggingface.co/egnch/tiny-voca-ru)
and [original Russian adaptation code](https://github.com/yilbegan/tiny-voca-ru)
for licensing, attribution and limitations.

The local ONNX pipeline uses full dictionary stress, the Atlas pronunciation
dictionary (844 explicit accents), speed 1.0, pitch range 1.2, 24 kHz mono,
half-second pauses between sections, and MP3 at 96 kbps. The French name
Cité de Pera is rendered as Cyrillic phonetic text for the Russian-only engine;
the published text is unchanged. The narration overlay records exact inputs,
hashes, measured section durations, levels and completeness.

To regenerate with Python 3.12 (only model/package download requires network;
no remote TTS service or API key):

```sh
python -m pip install "tiny-voca-ru[onnx]==0.2.3" soundfile imageio-ffmpeg==0.6.0 mutagen==1.47.0
python tools/check_turkey_qa.py
python tools/prepare_turkey_sound_queue.py --out .downloads/istanbul-queue.json
python tools/generate_istanbul_tiny_voca.py --queue .downloads/istanbul-queue.json --out tts-artifacts
```

Only a complete 118-track overlay may be merged with the verified media package.
The old Edge utility may still be used for Egypt (filter `--only egypt`); it
rejects Tiny Voca records instead of sending them to Edge.
