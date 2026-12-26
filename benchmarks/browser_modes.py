"""Benchmark of Chrome window modes for the MCP server (cuttings).

Which mode keeps Chrome out of the user's way while still rendering pages correctly and getting
Google results? Modes compared:

  visible              a normal window (the reference for screenshots)
  headless-honest      no window; Chrome reports itself as HeadlessChrome
  headless-disguised   no window; reports a regular Chrome (the original project's behaviour)
  minimized            a window minimized after start, background throttling switched off
  offscreen            a window moved outside the screen

Two suites:
  rendering  (no Google) - every mode, --reps repetitions, three kinds of pages: a long article with
             lazy images, a busy news homepage, a JavaScript-heavy social post. Measures start time,
             focus (which app is in front, after start and after every page), load+capture time, lazy
             images loaded, page height, blank screenshots, the difference from the visible mode's
             screenshot of the same round (and visible against visible as the noise floor), the quote
             highlight, and finding the post.
  google     a few image searches per mode, taking turns between modes, spaced out. Stops at the first
             CAPTCHA so the benchmark cannot make a block worse; the rest are recorded as not run.

Robustness: modes run in random order per round; every test has a time limit; errors are recorded
instead of stopping the run; Chrome is always closed; results are written after every test
(results.jsonl), and a report (report.md) at the end.

    python benchmarks/browser_modes.py --out /tmp/bench --reps 3"""

import argparse
import datetime
import json
import os
import platform
import random
import subprocess
import sys
import time

from benchmarks import mode_report, mode_suites
from cuttings.capture import page_shots


PAGES = {
    'article': 'https://en.wikipedia.org/wiki/Graphics_processing_unit',
    'news-home': 'https://www.bbc.com/news',
    'social-post': 'https://x.com/nvidia/status/2125030292440191362',
}
NO_THROTTLE = ['--disable-background-timer-throttling', '--disable-backgrounding-occluded-windows',
               '--disable-renderer-backgrounding']
MODES = {
    'visible': dict(show=True),
    'headless-honest': dict(show=False, fake_ua=False),
    'headless-disguised': dict(show=False, fake_ua=True),
    'minimized': dict(show=True, after='minimize', args=NO_THROTTLE),
    'offscreen': dict(show=True, after='offscreen'),
}
GOOGLE_QUERIES = ['red bicycle', 'mountain lake', 'city skyline at night', 'electric car', 'coffee cup',
                  'snowy forest', 'sailing boat', 'desert sunset', 'vintage camera', 'green tea field',
                  'old library', 'modern bridge', 'hot air balloon', 'lighthouse', 'street market']
POST_SELECTOR = 'article[data-testid="tweet"], article'
PAGE_TIMEOUT = 45


def frontmost():
    if sys.platform != 'darwin':
        return 'n/a'
    try:
        return subprocess.run(['osascript', '-e', 'tell application "System Events" to get name of first '
                               'process whose frontmost is true'], capture_output=True, text=True,
                              timeout=10).stdout.strip()
    except Exception:
        return '?'


def environment():
    chrome = '?'
    try:
        chrome = subprocess.run(['/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', '--version'],
                                capture_output=True, text=True, timeout=20).stdout.strip()
    except Exception:
        pass
    return {'date': datetime.datetime.now().isoformat(timespec='seconds'), 'os': platform.platform(),
            'python': platform.python_version(), 'chrome': chrome}


class Recorder(object):
    def __init__(self, folder):
        self.path = os.path.join(folder, 'results.jsonl')
        self.rows = []

    def add(self, row):
        self.rows.append(row)
        with open(self.path, 'a') as f:  # after every test: a crash loses nothing
            f.write(json.dumps(row) + '\n')
        print(json.dumps(row), flush=True)


def start(session, mode, profile):
    spec = MODES[mode]
    before = frontmost()
    t0 = time.time()
    browser = session.images.start_browser(
        None, spec['show'], profile, session.browser_proxy(), None,
        extra_arguments=['--proxy-bypass-list=<-loopback>'] + spec.get('args', []),
        extra_prefs={'webrtc.ip_handling_policy': 'disable_non_proxied_udp'},
        fake_headless_user_agent=spec.get('fake_ua', True))
    browser.set_page_load_timeout(PAGE_TIMEOUT)
    browser.set_script_timeout(60)
    page_shots.set_screenshot_size(browser, 1280)
    if spec.get('after') == 'minimize':
        browser.minimize_window()
    elif spec.get('after') == 'offscreen':
        browser.set_window_position(-3000, -3000)
    start_s = time.time() - t0
    time.sleep(1)
    return browser, start_s, before


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--out', required=True, help='folder for results, screenshots and the report')
    parser.add_argument('--reps', type=int, default=3, help='rounds of the rendering suite (default 3)')
    parser.add_argument('--google', type=int, default=3, help='Google searches per mode (default 3, 0 to skip)')
    parser.add_argument('--spacing', type=float, default=10, help='seconds between Google searches (default 10)')
    parser.add_argument('--profile', default=os.path.expanduser('~/.cuttings/chrome-profile'))
    parser.add_argument('--seed', type=int, default=None, help='random seed for the mode order')
    parser.add_argument('--modes', default=','.join(MODES), help='comma separated modes (default: all)')
    parser.add_argument('--report-only', action='store_true', help='rebuild report.md from the results in --out')
    args = parser.parse_args()
    for mode in list(MODES):
        if mode not in args.modes.split(','):
            del MODES[mode]
    os.makedirs(args.out, exist_ok=True)
    if args.report_only:
        with open(os.path.join(args.out, 'results.jsonl')) as f:
            rows = [json.loads(line) for line in f if line.strip()]
        with open(os.path.join(args.out, 'environment.json')) as f:
            env = json.load(f)
        print('Report: ' + mode_report.report(rows, env, args.out))
        return
    random.seed(args.seed)
    env = environment()
    with open(os.path.join(args.out, 'environment.json'), 'w') as f:
        json.dump(dict(env, reps=args.reps, google=args.google, spacing=args.spacing), f, indent=2)
    recorder = Recorder(args.out)
    mode_suites.rendering_suite(recorder, args.reps, args.profile, args.out)
    if args.google:
        mode_suites.google_suite(recorder, args.google, args.profile, args.spacing)
    print('\nReport: ' + mode_report.report(recorder.rows, env, args.out))


if __name__ == '__main__':
    main()
