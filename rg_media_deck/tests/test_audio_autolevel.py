"""RG Media Deck audio auto-loudness: real FFmpeg smoke and cache tests."""
import math
import subprocess
import tempfile
import unittest
from pathlib import Path

from audio_autolevel import (audio_filter, normalize_gain, cached_audio_path,
                             prepared_audio_path, prepare_audio, purge_cache)


class AutoLoudnessTests(unittest.TestCase):
    def test_gain_and_processing_limits(self):
        self.assertEqual(normalize_gain(-20), -20)
        self.assertEqual(normalize_gain(20), 20)
        self.assertEqual(normalize_gain(21), 0)
        self.assertEqual(normalize_gain(True), 0)
        self.assertIn('loudnorm=I=-16:TP=-1.5', audio_filter(10))
        self.assertIn('volume=10dB', audio_filter(10))
        self.assertIn('alimiter=', audio_filter(10))

    def test_real_video_audio_remux_and_cache(self):
        from imageio_ffmpeg import get_ffmpeg_exe
        ff = get_ffmpeg_exe()
        self.assertTrue(Path(ff).is_file(), 'Bundled FFmpeg is required')
        with tempfile.TemporaryDirectory() as dirname:
            folder = Path(dirname)
            source = folder / 'original.mkv'
            cache = folder / 'cache'
            args = [ff, '-hide_banner', '-loglevel', 'error', '-y',
                    '-f', 'lavfi', '-i', 'color=c=blue:s=160x90:r=10:d=1',
                    '-f', 'lavfi', '-i', 'sine=frequency=1000:sample_rate=48000:duration=1',
                    '-c:v', 'mpeg4', '-c:a', 'pcm_s16le',
                    '-shortest', str(source)]
            subprocess.run(args, check=True, timeout=35)
            original = source.read_bytes()
            result = prepare_audio(str(source), 5, cache, ffmpeg_exe=ff)
            self.assertIsNotNone(result, 'FFmpeg must produce a playable cache file')
            self.assertTrue(Path(result).is_file())
            self.assertNotEqual(Path(result).read_bytes(), original)
            self.assertEqual(source.read_bytes(), original, 'Source must remain untouched')
            self.assertEqual(prepared_audio_path(str(source), 5, cache), result)
            self.assertIsNone(prepared_audio_path(str(source), 0, cache))
            self.assertEqual(prepare_audio(str(source), 5, cache, ffmpeg_exe=ff), result)
            self.assertIsNone(prepare_audio(str(source), 10, cache,
                cancelled=lambda: True, ffmpeg_exe=ff))
            self.assertFalse(any(cache.glob('*.pending.mkv')))
            # Cache output must include working video and audio decoders.
            subprocess.run([ff, '-hide_banner', '-loglevel', 'error',
                            '-i', result, '-f', 'null', '-'],
                           check=True, timeout=35)

    def test_cache_key_includes_gain_and_source_metadata(self):
        with tempfile.TemporaryDirectory() as dirname:
            folder = Path(dirname)
            source = folder / 'video.mp4'
            source.write_bytes(b'first')
            a = cached_audio_path(str(source), 0, folder)
            b = cached_audio_path(str(source), 5, folder)
            self.assertNotEqual(a, b)
            source.write_bytes(b'changed content')
            self.assertNotEqual(a, cached_audio_path(str(source), 0, folder))


if __name__ == '__main__':
    unittest.main()
