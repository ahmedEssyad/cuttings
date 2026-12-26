"""A clip's track for framing: where the faces and the subject are, sample by sample, so an editor can crop
each shape itself and follow a person through a tall crop. Faces are located and followed, never identified.

Boxes are [x, y, w, h] as shares of the frame, origin top left; times are seconds from the clip's start."""

STEP = 0.5                # seconds between samples
MAX_SAMPLES = 600         # a longer clip is sampled further apart (the step is in the track)
NEAR = 1.5                # a face within this many face sizes of where a person was is the same person
SHOULDERS, ABOVE, BELOW = 3.0, 0.4, 2.0    # head and shoulders, in face widths and heights
ALONE = 0.7               # the share of spoken samples a face must be alone on screen to be called the speaker


def _clipped(x, y, w, h):
    x, y = max(0.0, float(x)), max(0.0, float(y))
    return [round(x, 4), round(y, 4), round(min(float(w), 1.0 - x), 4), round(min(float(h), 1.0 - y), 4)]


def _box(face):
    cx, cy, w, h = face[:4]
    return _clipped(cx - w / 2.0, cy - h / 2.0, w + min(0.0, cx - w / 2.0), h + min(0.0, cy - h / 2.0))


def head_and_shoulders(face):
    """The box around a person's head and shoulders, estimated from the face: three faces wide, from a little
    above the hair to two faces under the chin (cut at the frame)."""
    cx, cy, w, h = (float(v) for v in face[:4])
    left, top = cx - SHOULDERS * w / 2.0, cy - h / 2.0 - ABOVE * h
    return _clipped(left, top, SHOULDERS * w + min(0.0, left), (ABOVE + 1 + BELOW) * h + min(0.0, top))


def shot_of(moment, cuts):
    return sum(1 for cut in cuts or [] if cut <= moment)


def build(samples, cuts=(), subjects=None, spoken=(), step=STEP):
    """samples: [(time, [(cx, cy, w, h, score)])] of faces found; cuts: times of shot changes; subjects:
    {time: box} of what stands out when it was measured; spoken: times at which a word is said.
    Returns {'step', 'people': [{'id', 'samples', 'first', 'last', 'shot'}], 'main': the person with the
    most face over the clip, 'speaker', 'speaker_why', 'samples': [{'t', 'shot', 'faces': [{'person', 'box'}],
    'subject': box or None, 'subject_from': 'the largest face' (its head and shoulders, estimated) | 'saliency'
    (what stands out, when there is no face)}]}.
    A person is followed inside one shot only: after a cut, faces are new people."""
    people, rows = [], []
    for moment, faces in samples:
        shot, seen, found = shot_of(moment, cuts), set(), []
        for face in sorted(faces or [], key=lambda f: -f[2] * f[3]):
            cx, cy, w, h = face[:4]
            person = next((p for p in people if p['shot'] == shot and p['id'] not in seen and
                           abs(p['at'][0] - cx) < max(0.12, NEAR * w) and abs(p['at'][1] - cy) < max(0.12, NEAR * h)),
                          None)
            if person is None:
                person = {'id': 'p%d' % (len(people) + 1), 'shot': shot, 'first': moment, 'samples': 0, 'area': 0.0}
                people.append(person)
            person.update(at=(cx, cy), last=moment, samples=person['samples'] + 1, area=person['area'] + w * h)
            seen.add(person['id'])
            found.append({'person': person['id'], 'box': _box(face)})
        largest = max(faces or [], key=lambda f: f[2] * f[3], default=None)
        outside = (subjects or {}).get(moment)
        subject = head_and_shoulders(largest) if largest else outside
        rows.append({'t': round(moment, 2), 'shot': shot, 'faces': found, 'subject': subject,
                     'subject_from': 'the largest face' if largest else 'saliency' if outside else None})
    main = max(people, key=lambda p: p['area'])['id'] if people else None
    speaker, why = _speaker(rows, spoken, step)
    return {'step': step, 'main': main, 'speaker': speaker, 'speaker_why': why,
            'people': [{'id': p['id'], 'shot': p['shot'], 'samples': p['samples'], 'first': round(p['first'], 2),
                        'last': round(p['last'], 2)} for p in people],
            'samples': rows}


def _speaker(rows, spoken, step):
    """(person, why): the person who is the only face on screen while words are said - a soundbite. With
    several faces on screen nobody is named: who speaks cannot be told from where faces are."""
    spoken = sorted(spoken or [])
    if not spoken:
        return None, 'no words with times for this clip (transcribe the video first)'
    during = [row for row in rows if any(abs(row['t'] - t) <= step for t in spoken)]
    if not during:
        return None, 'no sample while words are said'
    alone = {}
    for row in during:
        if len(row['faces']) == 1:
            alone[row['faces'][0]['person']] = alone.get(row['faces'][0]['person'], 0) + 1
    if not alone:
        return None, ('no face on screen while words are said (a voice over pictures)'
                      if not any(row['faces'] for row in during) else
                      'several faces on screen while words are said: who speaks is not determined')
    person, count = max(alone.items(), key=lambda item: item[1])
    if count >= ALONE * len(during):
        return person, 'the only face on screen in %d of %d samples while words are said' % (count, len(during))
    return None, 'no single face is alone on screen for most of the words'


def steps(length):
    """(step, times) of the samples of a clip length seconds long: one at the start, then every step."""
    step = max(STEP, length / float(MAX_SAMPLES))
    return step, [round(step * i, 3) for i in range(int(length / step) + 1)]


def summary(track):
    """One line on a track, for a reply."""
    rows = track['samples']
    with_faces = sum(1 for row in rows if row['faces'])
    moving = [p for p in track['people'] if p['samples'] >= 2]
    line = '%d samples every %.1f s; a face in %d; %d %s followed' % (
        len(rows), track['step'], with_faces, len(moving), 'person' if len(moving) == 1 else 'people')
    if track['speaker']:
        line += '; speaker %s (%s)' % (track['speaker'], track['speaker_why'])
    return line
