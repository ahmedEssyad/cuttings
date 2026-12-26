"""Text and faces in frames."""


def detect_text(frame_paths, model_path):
    """For each picture: [(x, y, w, h)] of the text lines found, as fractions of the picture."""
    import cv2
    import numpy
    try:
        cv2.utils.logging.setLogLevel(cv2.utils.logging.LOG_LEVEL_ERROR)
    except AttributeError:
        pass
    model = cv2.dnn.TextDetectionModel_DB(model_path)
    model.setBinaryThreshold(0.3).setPolygonThreshold(0.5).setMaxCandidates(200).setUnclipRatio(2.0)
    model.setInputParams(1.0 / 255.0, (736, 736), (122.68, 116.67, 104.01), True)
    results = []
    for path in frame_paths:
        image = cv2.imread(path)
        if image is None:
            results.append([])
            continue
        height, width = image.shape[:2]
        boxes, _ = model.detect(image)
        found = []
        for box in boxes:
            x, y, w, h = cv2.boundingRect(numpy.array(box))
            x, y = max(0, x), max(0, y)
            w, h = min(w, width - x), min(h, height - y)
            if w > 2 and h > 2:
                found.append((x / float(width), y / float(height), w / float(width), h / float(height)))
        results.append(found)
    return results


CAPTION_TOP = 0.6     # captions, subtitles, name bars and tickers sit in the lower part of the picture
CAPTION_MAX_HEIGHT = 0.15


def overlay_text(text, region=None):
    """Only the text lines that are burned-in captions: subtitles, name labels (lower thirds), tickers - in
    the lower part of the picture (or of the region, for a template's inner video), not taller than a caption
    line. Text in the scene (a "European Parliament" backdrop, a sign, a slide) is left out.
    Returns (kept per frame, how many scene lines were left out)."""
    ry, rh = (region[1], region[3]) if region else (0.0, 1.0)
    kept, left = [], 0
    for boxes in text or []:
        mine = []
        for x, y, w, h in boxes:
            centre = (y + h / 2.0 - ry) / (rh or 1.0)
            if centre >= CAPTION_TOP and h <= CAPTION_MAX_HEIGHT:
                mine.append((x, y, w, h))
            else:
                left += 1
        kept.append(mine)
    return kept, left


def text_map(text, width, height, region=None, cells=160):
    """Where burned-in text is: a grid over the region (cells wide) holding, for each cell, the share of
    sampled frames with text there (1.0: always - a permanent caption bar or logo)."""
    import numpy
    rx, ry, rw, rh = region or (0, 0, width, height)
    columns = cells
    rows = max(1, int(round(cells * rh / float(rw))))
    grid = numpy.zeros((rows, columns), numpy.float32)
    frames = max(1, len(text or []))
    for boxes in text or []:
        seen = numpy.zeros_like(grid, dtype=bool)
        for x, y, w, h in boxes:
            left, top = (x * width - rx) / rw * columns, (y * height - ry) / rh * rows
            right, bottom = left + w * width / rw * columns, top + h * height / rh * rows
            l, t = max(0, int(left)), max(0, int(top))
            r, b = min(columns, int(numpy.ceil(right))), min(rows, int(numpy.ceil(bottom)))
            if r > l and b > t:
                seen[t:b, l:r] = True
        grid += seen
    return grid / frames


def text_places(grid):
    """'the bottom, the right' - where on the picture the text of a grid is."""
    import numpy
    if grid.sum() <= 0:
        return ''
    rows, columns = numpy.nonzero(grid > 0.15)
    if not len(rows):
        return ''
    places = []
    height, width = grid.shape
    for name, part in (('top', rows < height * 0.25), ('bottom', rows > height * 0.75),
                       ('left', columns < width * 0.25), ('right', columns > width * 0.75),
                       ('middle', (rows >= height * 0.25) & (rows <= height * 0.75) &
                        (columns >= width * 0.25) & (columns <= width * 0.75))):
        if part.mean() > 0.2:
            places.append(name)
    return ', '.join(places)


def detect_faces(frame_paths, model_path, min_score=0.7):
    """For each picture: [(cx, cy, w, h, score)] with the face centre and size as fractions of the picture."""
    import cv2  # optional: pip install opencv-python-headless
    try:
        cv2.utils.logging.setLogLevel(cv2.utils.logging.LOG_LEVEL_ERROR)
    except AttributeError:
        pass
    results = []
    detector = None
    for path in frame_paths:
        image = cv2.imread(path)
        if image is None:
            results.append([])
            continue
        height, width = image.shape[:2]
        if detector is None:
            detector = cv2.FaceDetectorYN.create(model_path, '', (width, height), min_score)
        detector.setInputSize((width, height))
        _, faces = detector.detect(image)
        results.append([((f[0] + f[2] / 2) / width, (f[1] + f[3] / 2) / height, f[2] / width, f[3] / height,
                         float(f[14])) for f in (faces if faces is not None else [])])
    return results
