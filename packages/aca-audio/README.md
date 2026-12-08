# aca-audio

Optional audio analysis for Cadence. Install it next to the assistant and the
`analyze_audio` tool starts answering `loudness` and `spectral` requests for exported audio files:

```bash
uv pip install ./packages/aca-audio        # from this repository
```

- **loudness**: integrated loudness (LUFS, ITU-R BS.1770-4 gating), loudness range (LU, EBU Tech 3342),
  maximum short-term and momentary loudness, sample peak (dBFS). True peak is not measured.
- **spectral**: energy per band (sub, bass, low mids, mids, high mids, highs), spectral centroid and
  85% roll-off, from the average spectrum.

Reads WAV files (PCM 16/24/32-bit, float 32/64-bit, mono or stereo). Measurements describe the file
you exported, not the open Live set; they are numbers, not a judgement of the mix.
