"""Whether another picture is a copy of ours: the same picture (resized, recompressed, mirrored), one
derived from it (a crop of ours, or a larger picture ours was cropped from), or something else.

Search engines call near-matches "exact"; only what this module confirms counts as a copy."""

SAME_BITS = 10        # difference-hash bits (of 64) within which two pictures are the same (thumbnails are blurred)
MIN_INLIERS = 12      # features in a consistent position for a derived picture
WORK_SIDE = 512       # both pictures are compared at this size (thumbnails are enlarged to it)
SHOWS_MORE = 0.1      # share of the other picture outside ours from which it "shows more" (ours is a crop of it)
FLAT_SHARE = 0.8      # of what it shows outside ours in one flat colour: borders or a frame, not more picture
FLAT_LEVELS = 10      # grey levels (of 255) around that colour that still count as it (thumbnails are JPEG)


def difference_hash(picture):
    """64-bit difference hash of a PIL picture: equal for the same picture resized or recompressed."""
    from PIL import Image
    small = picture.convert('L').resize((9, 8), Image.LANCZOS)
    pixels = list(small.get_flattened_data() if hasattr(small, 'get_flattened_data') else small.getdata())
    bits = 0
    for row in range(8):
        for column in range(8):
            bits = bits << 1 | (pixels[row * 9 + column] > pixels[row * 9 + column + 1])
    return bits


def hash_distance(first, second):
    return bin(first ^ second).count('1')


def compare(ours, other):
    """How other (PIL) relates to ours (PIL): {'kind': 'same' | 'derived' | 'different', 'mirrored',
    'covers': share of ours that other shows, 'extra': share of other outside ours, 'borders': True when
    that outside part is flat colour (letterboxing, padding, a frame): it adds borders, it does not show more}."""
    from PIL import ImageOps
    mirrored = ImageOps.mirror(other)
    plain, flipped = (hash_distance(difference_hash(ours), difference_hash(p)) for p in (other, mirrored))
    if min(plain, flipped) <= SAME_BITS:
        return {'kind': 'same', 'mirrored': flipped < plain, 'covers': 1.0, 'extra': 0.0}
    for is_mirrored, picture in ((False, other), (True, mirrored)):
        found = _overlap(ours, picture)
        if found:
            covers, extra, flat = found
            return {'kind': 'derived', 'mirrored': is_mirrored, 'covers': round(covers, 2), 'extra': round(extra, 2),
                    'borders': extra > SHOWS_MORE and flat >= FLAT_SHARE}
    return {'kind': 'different', 'mirrored': False, 'covers': 0.0, 'extra': 0.0}


def features(picture, side=WORK_SIDE, most=0):
    """What overlap compares a picture by: (its grey pixels, points, descriptors), to be kept when one picture is
    compared with many. most: the number of points looked at (0: all)."""
    import cv2
    gray = _gray(picture, side)
    return (gray,) + tuple(cv2.SIFT_create(nfeatures=most).detectAndCompute(gray, None))


def _gray(picture, side=WORK_SIDE):
    import numpy as np
    picture = picture.convert('L')
    scale = side / float(max(picture.size))
    size = (max(1, int(picture.width * scale)), max(1, int(picture.height * scale)))
    return np.array(picture.resize(size))


def _overlap(ours, other):
    return overlap(features(ours), features(other))


def overlap(ours, other):
    """(share of ours covered by other, share of other outside ours, share of that outside part in one flat
    colour) when other's features sit in one consistent place in ours, else None."""
    import cv2
    import numpy as np
    (first, kp1, des1), (second, kp2, des2) = ours, other
    if des1 is None or des2 is None or len(kp1) < MIN_INLIERS or len(kp2) < MIN_INLIERS:
        return None
    pairs = cv2.BFMatcher().knnMatch(des2, des1, k=2)
    good = [p[0] for p in pairs if len(p) == 2 and p[0].distance < 0.75 * p[1].distance]
    if len(good) < MIN_INLIERS:
        return None
    source = np.float32([kp2[m.queryIdx].pt for m in good]).reshape(-1, 1, 2)
    target = np.float32([kp1[m.trainIdx].pt for m in good]).reshape(-1, 1, 2)
    matrix, mask = cv2.findHomography(source, target, cv2.RANSAC, 5.0)
    if matrix is None or int(mask.sum()) < MIN_INLIERS or not _plausible(matrix):
        return None
    h, w = second.shape
    corners = cv2.perspectiveTransform(np.float32([[0, 0], [w, 0], [w, h], [0, h]]).reshape(-1, 1, 2), matrix)
    other_area = abs(cv2.contourArea(corners))
    oh, ow = first.shape
    frame = np.float32([[0, 0], [ow, 0], [ow, oh], [0, oh]])
    shared, _ = cv2.intersectConvexConvex(frame, corners.reshape(-1, 2).astype(np.float32))
    if other_area <= 0 or shared <= 0:
        return None
    return min(1.0, shared / float(ow * oh)), max(0.0, 1 - shared / other_area), _flat_outside(second, matrix, (ow, oh))


def _flat_outside(other, matrix, ours_size):
    """The share of other's pixels outside ours (ours drawn into other through the inverse mapping) that are
    one flat colour: 1.0 for letterboxing or padding, low when the picture goes on there."""
    import cv2
    import numpy as np
    try:
        back = np.linalg.inv(matrix)
    except np.linalg.LinAlgError:
        return 0.0
    ow, oh = ours_size
    inside = cv2.perspectiveTransform(np.float32([[0, 0], [ow, 0], [ow, oh], [0, oh]]).reshape(-1, 1, 2), back)
    mask = np.zeros(other.shape, np.uint8)
    cv2.fillConvexPoly(mask, np.int32(inside.reshape(-1, 2)), 1)
    outside = other[mask == 0].astype(np.int16)
    if outside.size < 50:
        return 0.0
    return float((np.abs(outside - int(np.median(outside))) <= FLAT_LEVELS).mean())


def _plausible(matrix):
    """A mapping that keeps the picture a picture: no fold, no squash to a line, little perspective."""
    import numpy as np
    det = float(np.linalg.det(matrix[:2, :2]))
    return 0.05 < det < 20 and abs(matrix[2, 0]) < 0.002 and abs(matrix[2, 1]) < 0.002
