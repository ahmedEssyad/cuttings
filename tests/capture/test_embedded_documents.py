"""The documents a page holds, read from its code."""
import unittest

from cuttings.capture import embedded_documents

BASE = 'https://site.example/guides/'


class EmbeddedDocumentsTest(unittest.TestCase):

    def test_links_frames_and_scripts(self):
        html = ('<a href="/files/Annual%20report.pdf#page=2">The <b>annual</b> report</a>'
                '<a href="notes.md" title="Notes"></a><a href="/about">About</a><a href="/robots.txt">robots</a>'
                '<iframe src="https://cdn.example/viewer/paper.PDF?v=2" title="The paper"></iframe>'
                '<object data="/files/form.pdf"></object>'
                "<script>const guide = '/dl/guide.txt', name = 'readme.md';</script>")
        found = embedded_documents.found(html, BASE)
        self.assertEqual([(d['url'], d['how'], d['title']) for d in found], [
            ('https://site.example/files/Annual%20report.pdf', 'link', 'The annual report'),
            ('https://site.example/guides/notes.md', 'link', 'Notes'),
            ('https://cdn.example/viewer/paper.PDF?v=2', 'shown', 'The paper'),
            ('https://site.example/files/form.pdf', 'shown', ''),
            ('https://site.example/dl/guide.txt', 'script', '')])

    def test_documents_in_a_sites_data(self):
        data = {'items': [{'name': 'Price list', 'file': '/files/prices.xlsx', 'picture': '/p.jpg',
                           'text': 'Read the guide.pdf\nfor more'}]}
        found = embedded_documents.in_data(data, 'https://site.example/api/files')
        self.assertEqual([(d['url'], d['title'], d['field']) for d in found],
                         [('https://site.example/files/prices.xlsx', 'Price list', 'file')])

    def test_endings(self):
        self.assertEqual(embedded_documents.ending('https://a.example/x/Paper.PDF?download=1'), 'pdf')
        self.assertEqual(embedded_documents.ending('https://a.example/pdf/page'), '')
        self.assertTrue(embedded_documents.is_file('https://a.example/README.md'))
