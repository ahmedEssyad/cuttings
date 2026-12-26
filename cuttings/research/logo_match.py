"""A logo found in a picture by its features (SIFT, RANSAC, a plausible homography)."""


# ------------------------------------------------------------------ the entity's logo in a picture
MIN_LOGO_INLIERS = 10


def _gray(path, max_side, background=255):
    import cv2
    import numpy as np
    from PIL import Image
    with Image.open(path) as picture:
        picture.load()
        if picture.mode in ('RGBA', 'LA', 'PA', 'P'):
            rgba = picture.convert('RGBA')
            flat = Image.new('RGBA', rgba.size, (background,) * 3 + (255,))
            flat.alpha_composite(rgba)
            picture = flat
        gray = np.array(picture.convert('L'))
    scale = max_side / float(max(gray.shape))
    if scale < 1:
        gray = cv2.resize(gray, (max(1, int(gray.shape[1] * scale)), max(1, int(gray.shape[0] * scale))),
                          interpolation=cv2.INTER_AREA)
    return gray


def logo_features(logo_path):
    """SIFT features of a logo, as dark-on-light and as light-on-dark (a logo appears both ways)."""
    import cv2
    sift = cv2.SIFT_create()
    variants = []
    for background in (255, 0):
        gray = _gray(logo_path, 600, background)
        # a tight crop around the mark, with a margin: features on the empty background are noise
        keypoints, descriptors = sift.detectAndCompute(gray, None)
        if descriptors is not None and len(keypoints) >= 8:
            variants.append((keypoints, descriptors))
        inverted = 255 - gray
        keypoints, descriptors = sift.detectAndCompute(inverted, None)
        if descriptors is not None and len(keypoints) >= 8:
            variants.append((keypoints, descriptors))
    return variants


def logo_inliers(picture_path, features, max_side=1400):
    """How many of the logo's features are found in the picture in a consistent position (0 = not there)."""
    import cv2
    import numpy as np
    if not features:
        return 0
    try:
        gray = _gray(picture_path, max_side)
    except Exception:
        return 0
    keypoints, descriptors = cv2.SIFT_create().detectAndCompute(gray, None)
    if descriptors is None or len(keypoints) < 8:
        return 0
    matcher = cv2.BFMatcher(cv2.NORM_L2)
    best = 0
    for logo_points, logo_descriptors in features:
        pairs = matcher.knnMatch(logo_descriptors, descriptors, k=2)
        good = [m for m, n in (p for p in pairs if len(p) == 2) if m.distance < 0.75 * n.distance]
        if len(good) < MIN_LOGO_INLIERS:
            best = max(best, 0)
            continue
        source = np.float32([logo_points[m.queryIdx].pt for m in good]).reshape(-1, 1, 2)
        target = np.float32([keypoints[m.trainIdx].pt for m in good]).reshape(-1, 1, 2)
        matrix, mask = cv2.findHomography(source, target, cv2.RANSAC, 5.0)
        if matrix is None or not _plausible(matrix):
            continue
        best = max(best, int(mask.sum()))
    return best


def _plausible(matrix):
    """A homography that maps a logo onto a picture without folding it or squashing it to a line."""
    import numpy as np
    det = float(np.linalg.det(matrix[:2, :2]))
    return 1e-4 < det < 1e4 and abs(matrix[2, 0]) < 0.01 and abs(matrix[2, 1]) < 0.01
