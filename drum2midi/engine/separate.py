"""Demucs: full mix -> drums and a drumless backing track."""

import numpy as np

from .io import SR


def split(audio: np.ndarray, progress=None, device: str = "cpu"):
    """(drums, everything else), both stereo."""
    import torch
    from demucs.api import Separator

    if audio.shape[0] == 1:
        audio = np.repeat(audio, 2, axis=0)
    audio = audio[:2]

    def on_segment(info):
        if progress and info["state"] == "end":
            progress(min(info["segment_offset"] / info["audio_length"], 1.0))

    # shifts=0: no random time shift, so the same input always gives the same MIDI.
    separator = Separator(model="htdemucs", device=device, shifts=0, callback=on_segment)
    _, stems = separator.separate_tensor(torch.from_numpy(audio.copy()), SR)
    drums = stems["drums"].cpu().numpy()
    # Subtracting keeps everything the model didn't call drums, with no losses.
    return drums, audio - drums
