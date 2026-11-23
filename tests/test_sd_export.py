from pathlib import Path
import subprocess
import tempfile
import unittest

from test_core import ROOT
from sd_export import ExportError, encode_range, export_tools, plan_range, probe, validate_range


def clip(start, end):
    return {'start_ms': start, 'end_ms': end}


class SdExportTests(unittest.TestCase):
    def test_range_offsets_across_boundaries_and_overlap(self):
        a, b, c = clip(1000, 3000), clip(2990, 5000), clip(5010, 7000)
        self.assertEqual(plan_range([a, b, c], 2400, 6100),
                         [(a, 1400, 600, 0), (b, 10, 2000, 0), (c, 0, 1090, 10)])

    def test_rejects_uncovered_reversed_and_long_ranges(self):
        for begin, end in [(True, 2), (2, 1), (0, 600001)]:
            with self.assertRaises(ExportError):
                validate_range(begin, end)
        for entries in [[clip(10, 1000), clip(1100, 2000)],
                        [clip(0, 1000), clip(5000, 8000)],
                        [clip(0, 1000), clip(1000, 1999)]]:
            with self.assertRaisesRegex(ExportError, 'sem gravação'):
                plan_range(entries, 0, 2000)

    @unittest.skipUnless(export_tools(), 'FFmpeg não instalado')
    def test_encodes_requested_range_with_three_sources_and_mixed_audio(self):
        tools = export_tools()
        ffmpeg, ffprobe = tools
        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder)
            sources = []
            for index, color in enumerate(('red', 'green', 'blue')):
                path = directory / f'{index}.mp4'
                args = [ffmpeg, '-v', 'error', '-f', 'lavfi', '-i', f'color={color}:s=64x48:r=10']
                if index != 1:
                    args += ['-f', 'lavfi', '-i', 'sine=500:sample_rate=48000', '-c:a', 'aac']
                subprocess.run(args + ['-t', '2', '-c:v', 'libx264', '-threads', '1', str(path)],
                               check=True, timeout=8)
                sources.append((path, (1500, 0, 0)[index], (500, 2000, 1800)[index], 0))
            target = directory / 'trecho.mp4'
            encode_range(tools, sources, target, 4300, 64 * 1024 * 1024, lambda: False)
            self.assertEqual(probe(ffprobe, target, lambda: False), (64, 48, 10, 4.3, True))
            for timestamp, channel in [(0.1, 0), (0.8, 1), (3.2, 2)]:
                pixel = subprocess.check_output([ffmpeg, '-v', 'error', '-ss', str(timestamp), '-i', str(target),
                                                 '-frames:v', '1', '-vf', 'scale=1:1', '-pix_fmt', 'rgb24',
                                                 '-f', 'rawvideo', '-'], timeout=8)
                self.assertEqual(max(range(3), key=lambda i: pixel[i]), channel)
