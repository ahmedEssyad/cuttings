"""Names in text (the do-not-show list): folded, whole words, other scripts."""

import re

from cuttings.media import timed_words


# ------------------------------------------------------------------ do-not-show list
def fold_names(text):
    """fold() for names: a possessive ("Doe's") still counts as the name."""
    return timed_words.fold(re.sub(r"['’]s\b", '', text or ''))


def name_forms(person):
    """The folded spellings of a listed person: the name and its aliases (2+ characters)."""
    forms = []
    for value in [person.get('name')] + list(person.get('aliases') or []):
        form = fold_names(value or '')
        if len(form) >= 2 and form not in forms:
            forms.append(form)
    return sorted(forms, key=len, reverse=True)


def mentions(text, people):
    """{name: times mentioned} for the listed people named in text (whole words only, so "Ann" does not
    match "Annual"; case, accents and punctuation do not matter)."""
    folded = fold_names(text)
    found = {}
    for person in people or []:
        forms = name_forms(person)
        if not forms or not folded:
            continue
        count = len(re.findall(r'(?<!\S)(?:%s)(?!\S)' % '|'.join(re.escape(f) for f in forms), folded))
        if count:
            found[person['name']] = count
    return found


def mention_times(words, people):
    """{name: [seconds]} where a listed person is named in a transcript ([(start, end, word)])."""
    folded = [fold_names(w) for _, _, w in words]
    found = {}
    for person in people or []:
        for form in name_forms(person):
            parts = form.split()
            for index in range(len(folded) - len(parts) + 1):
                window = ' '.join(f for f in folded[index:index + len(parts)])
                if window == form:
                    times = found.setdefault(person['name'], [])
                    if not any(abs(t - words[index][0]) < 1 for t in times):
                        times.append(words[index][0])
    return {name: sorted(times) for name, times in found.items()}
