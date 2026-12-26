"""storyboard: the project's research as one page in the user's browser."""

from cuttings.mcp_server import app, story_board


@app.server.tool(structured_output=False)
def storyboard(open: bool = True) -> str:
    """Everything the research found, as one page opened in the user's own browser (storyboard.html in the
    project, made again at each call): the story map's timeline oldest first - each person with the role they
    had then, each source with its captures (headline cards, quotes, screenshots) -, the people with their
    photos, who said what in their exact words in time order ([changed], latest), what story(action='check')
    asks, the leads the searches found that are not in the map yet (by year), and the material collected
    (pictures, captures, clips). Nothing is copied or sent: the page shows the project's own files. open=False
    only writes it."""
    path, data = story_board.write()
    if open:
        story_board.open_page(path)
    return ('Storyboard %s: %s\n%d events, %d people, %d views on %d question(s), %d to check, %d leads not in the map, '
            '%d pieces of material.' % ('opened in the browser' if open else 'written', path, len(data['events']),
                                         len(data['people']), sum(len(v['positions']) for q in data['questions']
                                                                  for v in q['voices']), len(data['questions']),
                                         len(data['findings']), len(data['leads']) + data['more_leads'],
                                         len(data['material'])))
