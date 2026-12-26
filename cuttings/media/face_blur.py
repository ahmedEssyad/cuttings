"""Blurring every face of a clip."""


# ------------------------------------------------------------------ blurring faces
class FaceBlur:
    """Blurs every face found in each frame (BGR numpy arrays) of a clip. Faces are located, nobody is
    identified. A face stays blurred for `hold` frames after it was last found, so a detection that
    misses a frame or two does not let it show."""

    def __init__(self, model_path, width, height, hold=8, min_score=0.6, detect_width=960):
        import cv2
        try:
            cv2.utils.logging.setLogLevel(cv2.utils.logging.LOG_LEVEL_ERROR)
        except AttributeError:
            pass
        self.cv2 = cv2
        self.width, self.height = width, height
        self.scale = min(1.0, detect_width / float(width))
        self.size = (max(1, int(width * self.scale)), max(1, int(height * self.scale)))
        self.detector = cv2.FaceDetectorYN.create(model_path, '', self.size, min_score)
        self.hold, self.history = hold, []
        self.frames = self.frames_with_faces = 0

    def boxes(self, frame):
        small = frame if self.scale == 1.0 else self.cv2.resize(frame, self.size, interpolation=self.cv2.INTER_AREA)
        _, faces = self.detector.detect(small)
        return [tuple(float(v) / self.scale for v in f[:4]) for f in (faces if faces is not None else [])]

    def __call__(self, frame):
        found = self.boxes(frame)
        self.frames += 1
        self.frames_with_faces += bool(found)
        self.history = (self.history + [found])[-self.hold:]
        for boxes in self.history:
            for box in boxes:
                blur_box(frame, box, self.cv2)
        return frame


def blur_box(frame, box, cv2):
    """Pixelate and blur a face box (x, y, w, h), enlarged to cover hair and chin."""
    height, width = frame.shape[:2]
    x, y, w, h = box
    x0, y0 = int(max(0, x - w * 0.25)), int(max(0, y - h * 0.35))
    x1, y1 = int(min(width, x + w * 1.25)), int(min(height, y + h * 1.2))
    if x1 - x0 < 2 or y1 - y0 < 2:
        return
    region = frame[y0:y1, x0:x1]
    small = cv2.resize(region, (max(1, (x1 - x0) // 14), max(1, (y1 - y0) // 14)), interpolation=cv2.INTER_AREA)
    blocks = cv2.resize(small, (x1 - x0, y1 - y0), interpolation=cv2.INTER_NEAREST)
    frame[y0:y1, x0:x1] = cv2.GaussianBlur(blocks, (0, 0), max(2.0, (x1 - x0) / 25.0))
