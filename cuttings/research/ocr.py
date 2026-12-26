"""Text in pictures with macOS Vision (a small Swift helper built once)."""

import hashlib
import json
import os
import shutil
import subprocess
import tempfile


# ------------------------------------------------------------------ text in the picture (macOS Vision)
OCR_SWIFT = r'''
import Foundation
import Vision
import AppKit
// cuttings-ocr <image>...: one JSON line per image {"file", "lines": [{"text", "confidence", "box": [x, y, w, h]}]}
// (box: share of the picture, origin top-left)
for path in CommandLine.arguments.dropFirst() {
    var lines: [[String: Any]] = []
    var problem: String? = nil
    if let image = NSImage(contentsOfFile: path), let cg = image.cgImage(forProposedRect: nil, context: nil, hints: nil) {
        let request = VNRecognizeTextRequest()
        request.recognitionLevel = .accurate
        request.usesLanguageCorrection = true
        if #available(macOS 13.0, *) { request.automaticallyDetectsLanguage = true }
        do {
            try VNImageRequestHandler(cgImage: cg, options: [:]).perform([request])
            for observation in request.results ?? [] {
                guard let best = observation.topCandidates(1).first else { continue }
                let b = observation.boundingBox
                lines.append(["text": best.string, "confidence": best.confidence,
                              "box": [b.origin.x, 1 - b.origin.y - b.size.height, b.size.width, b.size.height]])
            }
        } catch { problem = error.localizedDescription }
    } else { problem = "cannot read the picture" }
    var out: [String: Any] = ["file": path, "lines": lines]
    if let p = problem { out["error"] = p }
    let data = try! JSONSerialization.data(withJSONObject: out)
    print(String(data: data, encoding: .utf8)!)
}
'''


class OcrUnavailable(Exception):
    pass


def ocr_binary(folder=None):
    """The compiled text reader (built once with swiftc, about 4 s; rebuilt when its source changes)."""
    folder = folder or os.path.expanduser('~/.cuttings/bin')
    version = hashlib.sha256(OCR_SWIFT.encode('utf-8')).hexdigest()[:12]
    binary = os.path.join(folder, 'cuttings-ocr-' + version)
    if os.path.isfile(binary) and os.access(binary, os.X_OK):
        return binary
    swiftc = shutil.which('swiftc')
    if not swiftc or not os.path.exists('/System/Library/Frameworks/Vision.framework'):
        raise OcrUnavailable('needs macOS with the Xcode command line tools (swiftc)')
    os.makedirs(folder, exist_ok=True)
    work = tempfile.mkdtemp(prefix='cuttings-ocr-')
    try:
        source = os.path.join(work, 'ocr.swift')
        with open(source, 'w', encoding='utf-8') as f:
            f.write(OCR_SWIFT)
        done = subprocess.run([swiftc, '-O', source, '-o', os.path.join(work, 'cuttings-ocr')], capture_output=True,
                              text=True, timeout=300, stdin=subprocess.DEVNULL)
        if done.returncode != 0:
            raise OcrUnavailable('the text reader could not be built: %s' % (done.stderr or '').strip()[:300])
        os.replace(os.path.join(work, 'cuttings-ocr'), binary)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return binary


def read_text(paths, binary=None, timeout=240):
    """{path: [{'text', 'confidence', 'box'}]} for pictures (one run for all of them: the reader starts in
    about a second, then each picture takes a fraction of one)."""
    paths = [p for p in paths if p]
    if not paths:
        return {}
    binary = binary or ocr_binary()
    done = subprocess.run([binary] + list(paths), capture_output=True, text=True, timeout=timeout,
                          stdin=subprocess.DEVNULL)
    found = {}
    for line in done.stdout.splitlines():
        try:
            item = json.loads(line)
        except ValueError:
            continue
        found[item.get('file')] = [l for l in item.get('lines') or [] if (l.get('confidence') or 0) >= 0.3]
    return found


def picture_words(lines):
    return ' \n '.join(l.get('text') or '' for l in lines or [])
