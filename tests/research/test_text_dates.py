"""When things happened, as an article's text says it: dates in English, French and Arabic, the publication date
for the missing year and for 'yesterday' or 'on Tuesday', quoted words, old stories re-dated, periods."""

import datetime
import unittest

from cuttings.research import story_angles, text_dates

PUBLISHED = datetime.date(2026, 12, 10)      # a Thursday


def dates(text, published=PUBLISHED):
    return [(d['date'], d['precision'], d['how']) for d in text_dates.dates_in(text, published)]


class TestDatesInText(unittest.TestCase):

    def test_french(self):
        found = dates("Le 1er juillet 2018, il a dit non. Hier, l'opposition a réagi. Lundi, le parti a publié un texte.")
        self.assertIn(('2018-07-01', 'day', 'written'), found)
        self.assertIn(('2026-12-09', 'day', 'from the publication date'), found)
        self.assertIn(('2026-12-07', 'day', 'from the publication date (weekday)'), found)

    def test_english(self):
        found = dates('On Dec. 3 the minister said the vote of March 2016 was valid. Section 3 may apply. '
                      'The report came out on November 20, 2026.')
        self.assertIn(('2026-12-03', 'day', 'year from the publication date'), found)
        self.assertIn(('2016-03', 'month', 'written'), found)
        self.assertIn(('2026-11-20', 'day', 'written'), found)
        self.assertEqual(len([d for d in found if d[0].startswith('2026-05')]), 0)   # "3 may" is not a date

    def test_arabic_both_month_forms_and_arabic_digits(self):
        found = dates('أعلن يوم 22 أكتوبر 2025 أن الحوار يبدأ في يناير ٢٠٢٦، وفي 7 ديسمبر الجاري، و3 آذار 2024. '
                      'الاثنين المقبل')
        self.assertIn(('2025-10-22', 'day', 'written'), found)
        self.assertIn(('2026-01', 'month', 'written'), found)
        self.assertIn(('2026-12-07', 'day', 'year from the publication date'), found)
        self.assertIn(('2024-03-03', 'day', 'written'), found)
        self.assertIn(('2026-12-14', 'day', 'from the publication date (weekday)'), found)   # the coming Monday

    def test_numbers_day_first_and_iso(self):
        found = dates('Le 25/12/2016, le 10/07/2026, puis le 2026-03-30.')
        self.assertIn(('2016-12-25', 'day', 'written'), found)
        self.assertIn(('2026-07-10', 'day', 'order unsure'), found)
        self.assertIn(('2026-03-30', 'day', 'written'), found)

    def test_a_day_and_month_take_the_nearest_year(self):
        self.assertEqual(dates('le 28 décembre', datetime.date(2027, 1, 3))[0][0], '2026-12-28')

    def test_without_a_publication_date_no_guess(self):
        self.assertEqual(dates('Hier, le 3 mai, rien.', None), [])

    def test_years_alone_are_listed_apart(self):
        found = text_dates.dates_in('En 2016 et en 2017 puis en 2016.', PUBLISHED)
        lines = text_dates.lines(found, [], PUBLISHED)
        self.assertEqual(lines, ['Years named alone: 2016 (x2), 2017'])


class TestQuotesAndOldStories(unittest.TestCase):

    def test_quotes_with_their_surroundings(self):
        text = ('Le ministre a déclaré : « Le troisième mandat est une réclamation populaire » devant la presse. '
                'Il a ajouté “nous respecterons la constitution quoi qu’il arrive”, selon Cridem.')
        quotes = text_dates.quotes_in(text)
        self.assertEqual([q['quote'][:14] for q in quotes], ['Le troisième m', 'nous respecter'])
        self.assertIn('Le ministre a déclaré', quotes[0]['before'])
        self.assertIn('selon Cridem', quotes[1]['after'])

    def test_short_quoted_words_are_not_quotes(self):
        self.assertEqual(text_dates.quotes_in('the so-called "third term" idea'), [])

    def test_old_story_re_dated(self):
        text = 'Le 12 mars 2016, le président a dit oui. Le 3 avril 2016, il a répondu.'
        warning = text_dates.old_story(text_dates.dates_in(text, datetime.date(2024, 5, 1)), datetime.date(2024, 5, 1))
        self.assertIn('2016-04 or earlier', warning)
        self.assertIn('re-published under a new date', warning)
        self.assertIn('2024-05-01', warning)

    def test_one_recent_date_clears_it(self):
        text = 'Le 12 mars 2016, il a dit oui. Le 3 avril 2016, non. Le 20 avril 2024, il a confirmé.'
        self.assertIsNone(text_dates.old_story(text_dates.dates_in(text, datetime.date(2024, 5, 1)), datetime.date(2024, 5, 1)))


class TestPeriods(unittest.TestCase):

    def test_bounds(self):
        self.assertEqual(text_dates.bound('2018'), datetime.date(2018, 1, 1))
        self.assertEqual(text_dates.bound('2018', end=True), datetime.date(2018, 12, 31))
        self.assertEqual(text_dates.bound('2024-02', end=True), datetime.date(2024, 2, 29))
        with self.assertRaises(ValueError):
            text_dates.bound('last year')

    def test_years_then_months_then_equal_spans(self):
        years = text_dates.periods(datetime.date(2016, 3, 1), datetime.date(2019, 6, 30))
        self.assertEqual(years[0], (datetime.date(2016, 3, 1), datetime.date(2016, 12, 31)))
        self.assertEqual(len(years), 4)
        months = text_dates.periods(datetime.date(2026, 9, 1), datetime.date(2026, 12, 19))
        self.assertEqual([m[0].month for m in months], [9, 10, 11, 12])
        spans = text_dates.periods(datetime.date(2006, 1, 1), datetime.date(2026, 12, 31))
        self.assertEqual(len(spans), 7)                    # 21 years: 3 whole years each
        self.assertEqual((spans[0][0], spans[-1][1]), (datetime.date(2006, 1, 1), datetime.date(2026, 12, 31)))


class TestArabicHeadlinesGroup(unittest.TestCase):

    def test_two_arabic_headlines_of_one_event_go_together(self):
        records = [{'title': 'المعارضة الموريتانية ترفض تعديل المواد المحصنة في الحوار', 'source': 'الأخبار',
                    'published': '2026-12-01'},
                   {'title': 'حزب تواصل يرفض نقاش المواد المحصنة في الحوار الوطني', 'source': 'صحراء ميديا',
                    'published': '2026-12-05'},
                   {'title': 'ارتفاع أسعار الذهب في الأسواق العالمية', 'source': 'العربية', 'published': '2026-12-04'}]
        groups = story_angles.group_stories(records)
        self.assertEqual(len(groups[0]['records']), 2)
        self.assertEqual((groups[0]['first'], groups[0]['newest']), ('2026-12-01', '2026-12-05'))


class TestAnalysisLookingBack(unittest.TestCase):

    def test_a_text_naming_its_own_year_is_not_an_old_story(self):
        text = 'En octobre 2005, la commission a siégé. Le 12 juillet 2006, la loi est adoptée. En 2018, le débat revient.'
        found = text_dates.dates_in(text, datetime.date(2018, 7, 23))
        self.assertIsNone(text_dates.old_story(found, datetime.date(2018, 7, 23)))


class TestMauritaniaRetest(unittest.TestCase):
    """Found retesting on the Mauritania subject (19 Dec 2026)."""

    def test_arab_papers_write_both_month_names(self):
        found = dates('استفتاء 25 حزيران/يونيو 2006 ثم القانون بتاريخ 12 تموز/يوليو 2006 وانقلاب آب/أغسطس 2005',
                      datetime.date(2026, 8, 20))
        self.assertEqual([d[0] for d in found], ['2006-06-25', '2006-07-12', '2005-08'])

    def test_the_earlier_of_the_page_date_and_the_listed_date(self):
        day, note = text_dates.first_published('2026-12-19', '2024-08-02 07:00 UTC')     # Cridem, stamped today
        self.assertEqual(day, datetime.date(2024, 8, 2))
        self.assertIn('Dates disagree', note)
        day, note = text_dates.first_published('2018-09-21', '2024-08-13 07:00 UTC')     # Africanews, listed late
        self.assertEqual(day, datetime.date(2018, 9, 21))
        self.assertEqual(text_dates.first_published('2026-10-22', '2026-10-21 23:00 UTC'), (datetime.date(2026, 10, 22), ''))

    def test_many_years_in_spans_of_whole_years(self):
        spans = text_dates.periods(datetime.date(2016, 1, 1), datetime.date(2026, 12, 19))
        self.assertEqual([(a.year, b.year) for a, b in spans], [(2016, 2017), (2018, 2019), (2020, 2021), (2022, 2023),
                                                                 (2024, 2025), (2026, 2026)])


class TestElectionArticles(unittest.TestCase):

    def test_a_weekday_before_a_date_is_that_date(self):
        found = dates('Macron s\'est entretenu lundi 29 juillet avec le président élu, qui doit succéder jeudi 1er août.',
                      datetime.date(2019, 6, 23))
        self.assertEqual([d[0] for d in found], ['2019-07-29', '2019-08-01'])

    def test_dates_after_the_article_are_said(self):
        text = 'Le Conseil Constitutionnel a confirmé le 1er juillet 2019 la victoire. Le scrutin du 22 juin 2019.'
        published = datetime.date(2019, 6, 23)
        lines = text_dates.lines(text_dates.dates_in(text, published), [], published)
        self.assertIn("Dates after the article's own date (2019-06-23): 2019-07-01", '\n'.join(lines))
