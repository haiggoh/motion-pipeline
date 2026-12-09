"""The preview mixes the masters' VO and SFX tracks (user decision 2026-12-09). Before, the concat
demuxer took only the FIRST audio stream (VO), so a project's sound effects were inaudible in
default_preview.mp4: dogfood of 0.9.6, master SFX track -24 dB, preview -91 dB. The masters keep
VO and SFX as separate tracks for the edit; only the preview mixes them. Real ffmpeg on purpose."""
import shutil
import subprocess

import pytest

from motion_pipeline import audio_mux

pytestmark = pytest.mark.skipif(not shutil.which('ffmpeg'), reason='ffmpeg not on PATH')


def _tone(path, hz):
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i',
                    f'sine=frequency={hz}:duration=0.5', '-ar', '48000', path], check=True)


def _master(tmp_path, i, vo_tone, sfx_tone):
    """A scene master built by the product's own mux_scene (the shape render_scene.sh writes),
    never a hand-rolled one: ffmpeg's default audio pick depends on the tracks' channel counts."""
    video = str(tmp_path / f'video_{i}.mp4')
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i',
                    'testsrc=size=160x90:rate=30:duration=0.5', '-c:v', 'libx264',
                    '-pix_fmt', 'yuv420p', video], check=True)
    vo = cues = None
    if vo_tone:
        vo = str(tmp_path / 'vo.wav')
        _tone(vo, vo_tone)
    if sfx_tone:
        sfx = str(tmp_path / 'sfx.wav')
        _tone(sfx, sfx_tone)
        cues = [{'time': 0.0, 'file': sfx, 'gain_db': 0.0}]
    out = str(tmp_path / f'scene_{i}.mov')
    audio_mux.mux_scene(video, out, 0.0, 0.5, vo, cues or [])
    return out


def _peak_db(path):
    r = subprocess.run(['ffmpeg', '-v', 'info', '-i', path, '-map', '0:a', '-af', 'volumedetect',
                        '-f', 'null', '-'], capture_output=True, text=True, check=True)
    line = next(ln for ln in r.stderr.splitlines() if 'max_volume' in ln)
    return float(line.split('max_volume:')[1].split('dB')[0])


def _preview(tmp_path, vo_tone, sfx_tone):
    movs = [_master(tmp_path, i, vo_tone, sfx_tone) for i in range(2)]
    out = str(tmp_path / 'default_preview.mp4')
    audio_mux.preview(movs, out)
    return out


def test_preview_carries_the_sound_effects(tmp_path):
    out = _preview(tmp_path, vo_tone=None, sfx_tone=1000)
    assert _peak_db(out) > -40, 'SFX inaudible in the preview (VO-only preview)'


def test_preview_still_carries_the_voiceover(tmp_path):
    """Control: mixing must not drop the VO either."""
    out = _preview(tmp_path, vo_tone=440, sfx_tone=None)
    assert _peak_db(out) > -40, 'VO lost from the preview'


def test_an_unreadable_master_fails_loudly_not_as_a_silent_preview(tmp_path):
    """QC finding: a failed ffprobe read as '0 tracks' and gave an audio-less preview."""
    bad = str(tmp_path / 'not_a_movie.mov')
    with open(bad, 'w') as f:
        f.write('not a movie\n')
    with pytest.raises(RuntimeError, match='ffprobe failed'):
        audio_mux.preview([bad], str(tmp_path / 'p.mp4'))


def test_masters_with_different_track_counts_still_preview(tmp_path):
    """No-crash guard (QC question): a later master with fewer tracks than the first one. The
    concat demuxer takes the first file's layout and tolerates the shorter one (measured
    2026-12-09), so the first master decides the track count and the preview still renders."""
    full = _master(tmp_path, 0, vo_tone=440, sfx_tone=1000)
    vo_only = str(tmp_path / 'vo_only.mov')
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', full, '-map', '0:v', '-map', '0:a:0',
                    '-c', 'copy', vo_only], check=True)
    out = str(tmp_path / 'mixed_preview.mp4')
    audio_mux.preview([full, vo_only], out)
    assert _peak_db(out) > -40
