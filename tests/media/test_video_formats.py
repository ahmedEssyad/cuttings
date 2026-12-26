"""What a video weighs before it is downloaded, and its site's captions as timed words."""

import json
import unittest

from cuttings.media import captions, video_formats

MB = 1000000


def talk():
    """A two-hour talk as a video site lists it: three sizes, two codecs, one sound track."""
    sound = {'format_id': 'a', 'vcodec': 'none', 'acodec': 'opus', 'filesize': 120 * MB}
    forms = [sound,
             {'format_id': '360', 'vcodec': 'av01.0.01M.08', 'acodec': 'none', 'width': 640, 'height': 360, 'fps': 25,
              'filesize': 140 * MB},
             {'format_id': '720', 'vcodec': 'av01.0.05M.08', 'acodec': 'none', 'width': 1280, 'height': 720, 'fps': 25,
              'filesize': 390 * MB},
             {'format_id': '1080h', 'vcodec': 'avc1.640028', 'acodec': 'none', 'width': 1920, 'height': 1080, 'fps': 25,
              'filesize_approx': 1400 * MB},
             {'format_id': '1080', 'vcodec': 'av01.0.08M.08', 'acodec': 'none', 'width': 1920, 'height': 1080, 'fps': 25,
              'filesize': 635 * MB}]
    return {'duration': 6627, 'formats': forms, 'requested_formats': [forms[-1], sound]}


class TestSizes(unittest.TestCase):

    def test_a_download_counts_the_picture_and_the_sound(self):
        got = video_formats.taken(talk())
        self.assertEqual((got['bytes'], got['exact'], got['streams'], got['height']), (755 * MB, True, 2, 1080))

    def test_a_size_the_site_does_not_say_is_not_guessed(self):
        info = talk()
        del info['requested_formats'][0]['filesize']
        info['duration'] = None
        self.assertIsNone(video_formats.taken(info)['bytes'])

    def test_without_a_stated_size_the_bit_rate_and_length_give_it(self):
        self.assertEqual(video_formats.size({'tbr': 800}, 100), (10 * MB, False))

    def test_each_height_with_its_sound_and_the_other_codecs(self):
        rows = video_formats.per_height(talk())
        self.assertEqual([(row['height'], row['size_mb'], row['codec']) for row in rows],
                         [(360, 260.0, 'AV1'), (720, 510.0, 'AV1'), (1080, 755.0, 'AV1')])
        self.assertEqual(rows[2]['codecs'], {'AV1': 755.0, 'H.264': 1520.0})
        self.assertTrue(rows[0]['exact'])

    def test_a_vertical_video_is_measured_on_its_shorter_side(self):
        info = {'formats': [{'vcodec': 'avc1', 'acodec': 'mp4a', 'width': 720, 'height': 1280, 'filesize': 9 * MB}]}
        self.assertEqual(video_formats.per_height(info)[0]['height'], 720)

    def test_a_part_is_its_share_of_the_video(self):
        self.assertAlmostEqual(video_formats.part_share((3600, 3620), 6627), 20 / 6627.0)
        self.assertAlmostEqual(video_formats.part_share((6600, None), 6627), 27 / 6627.0)
        self.assertEqual(video_formats.part_share(None, 6627), 1.0)
        self.assertEqual(video_formats.part_share((10, 20), None), 1.0)

    def test_the_largest_height_that_fits_the_limit(self):
        rows = video_formats.per_height(talk())
        self.assertEqual(video_formats.fitting(rows, 600, 1080)['height'], 720)
        self.assertEqual(video_formats.fitting(rows, 500, 1080)['height'], 360)
        self.assertIsNone(video_formats.fitting(rows, 100, 1080))


class TestCaptions(unittest.TestCase):

    def test_speech_recognition_times_each_word(self):
        text = json.dumps({'events': [
            {'tStartMs': 1000, 'dDurationMs': 3000, 'segs': [{'utf8': 'we'}, {'utf8': ' are', 'tOffsetMs': 400},
                                                             {'utf8': ' ready', 'tOffsetMs': 900}]},
            {'tStartMs': 2500, 'dDurationMs': 100, 'segs': [{'utf8': '\n'}]}]})
        self.assertEqual(captions.from_json3(text), [(1.0, 1.4, 'we'), (1.4, 1.9, 'are'), (1.9, 4.0, 'ready')])

    def test_a_written_line_shares_its_time_between_its_words(self):
        text = json.dumps({'events': [{'tStartMs': 10000, 'dDurationMs': 2000, 'segs': [{'utf8': 'Good evening'}]}]})
        self.assertEqual(captions.from_json3(text), [(10.0, 11.0, 'Good'), (11.0, 12.0, 'evening')])

    def test_webvtt_lines_and_rolling_repeats(self):
        vtt = ('WEBVTT\n\n00:00:01.000 --> 00:00:03.000\nfirst <c>line</c>\n\n'
               '00:00:03.000 --> 00:00:05.000\nfirst line\nsecond line\n\n1:00:00.000 --> 1:00:01.000\nlate\n')
        found = captions.from_vtt(vtt)
        self.assertEqual([word for _, _, word in found], ['first', 'line', 'second', 'line', 'late'])
        self.assertEqual(found[0][:2], (1.0, 2.0))
        self.assertEqual(found[-1][0], 3600.0)

    def test_written_captions_first_and_never_a_translation(self):
        info = {'language': 'fr', 'subtitles': {}, 'automatic_captions': {
            'en': [{'ext': 'json3', 'url': 'https://x/en'}], 'fr-orig': [{'ext': 'vtt', 'url': 'https://x/fr'}]}}
        found, language, kind = captions.track(info, ['en'])
        self.assertEqual((found['url'], language, kind), ('https://x/fr', 'fr', 'automatic'))
        info['subtitles'] = {'en-GB': [{'ext': 'vtt', 'url': 'https://x/written'}], 'live_chat': [{'ext': 'json'}]}
        self.assertEqual(captions.track(info, ['en'])[0]['url'], 'https://x/written')

    def test_no_captions(self):
        self.assertIsNone(captions.track({'language': 'en'}, [None]))


if __name__ == '__main__':
    unittest.main()
