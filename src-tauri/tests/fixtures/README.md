# Test audio fixtures

Both files are synthetic speech. Neither is a recording of a real person.

| File | Content |
| --- | --- |
| `two_speakers.wav` | 4 long turns, two voices |
| `two_speakers_dense.wav` | 8 shorter turns, the same two voices |

They were generated with macOS `say`, using the built-in "Daniel" and
"Samantha" voices, and added in 90a3536 ("feat: Diarizer trait with a
sherpa-onnx implementation") for the diarization tests. The test comment that
recorded this was deleted along with the Rust diarization code in 46a0e33.

No test references these files at the moment.
