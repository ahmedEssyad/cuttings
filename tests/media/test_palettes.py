"""A full palette from a brand's own colours."""

from cuttings.media import palettes


def colours(*values):
    return [{'hex': value, 'source': 'test'} for value in values]


def test_colours_are_read_however_they_are_written():
    assert palettes.parse('#ABC') == '#aabbcc'
    assert palettes.parse('color: rgb(4, 199, 253)') == '#04c7fd'
    assert palettes.parse('rgba(0 0 0 / 20%)') is None           # mostly transparent: not a colour of the brand
    assert palettes.parse('#0068b5ff') == '#0068b5'
    assert palettes.parse('no colour here') is None


def test_what_a_site_states_most_telling_first():
    html = ('<meta name="theme-color" content="#0068B5"><style>:root{--brand-accent: rgb(4, 199, 253); --gap: 4px;'
            '--grey-100:#eeeeee; --brand-accent-hover:#0aa; --link-onetrust:#3860be; --primary-text:#111}'
            ' a{color:#00aa55} b{color:#00aa55} i{color:#00aa55;background:#fff}</style>')
    found = palettes.site_colours(html, ['.x{color:#123456}'], {'background_color': '#ffffff'})
    assert [(c['hex'], c['source']) for c in found] == [
        ('#0068b5', 'site: theme-color'), ('#ffffff', 'site: web app background color'),
        ('#04c7fd', 'site: style variable --brand-accent'), ('#00aa55', 'site: styles (3 uses)')]


def test_greys_are_not_a_brand_colour():
    assert palettes.is_neutral('#231f20') and palettes.is_neutral('#ffffff') and palettes.is_neutral('#8a8d8f')
    assert not palettes.is_neutral('#0068b5')
    assert palettes.full(colours('#111111', '#ffffff')) is None


def test_main_colour_others_and_own_neutrals():
    found = palettes.full(colours('#ffffff', '#0068b5', '#0069b6', '#04c7fd', '#000000'))
    assert found['primary']['hex'] == '#0068b5'
    assert [c['hex'] for c in found['secondary']] == ['#04c7fd']          # a near twin of the main colour is not another
    assert found['neutrals'] == {'dark': '#000000', 'light': '#ffffff'}
    assert found['text_on'] == {'#0068b5': 'white', '#04c7fd': 'black'}
    assert found['on_dark']['shade'] == {'hex': '#000000', 'from': 'own'}
    assert found['on_dark']['ink']['from'] == 'own' and found['on_dark']['ink']['contrast'] == 21.0


def test_every_drawing_colour_is_readable_on_its_ground():
    for brand in ('#0068b5', '#e60012', '#ffd100', '#00a651', '#1a1a6e', '#f5e6c8'):
        found = palettes.full(colours(brand))
        for ground in ('on_dark', 'on_light'):
            roles = found[ground]
            assert roles['ink']['contrast'] >= palettes.TEXT_CONTRAST and roles['muted']['contrast'] >= palettes.TEXT_CONTRAST
            assert roles['accent']['contrast'] >= palettes.MARK_CONTRAST and roles['alarm']['contrast'] >= palettes.MARK_CONTRAST


def test_a_colour_already_readable_stays_the_brands_own():
    found = palettes.full(colours('#ffd100'))
    assert found['on_dark']['accent'] == {'hex': '#ffd100', 'from': 'own', 'contrast': found['on_dark']['accent']['contrast']}
    assert found['on_light']['accent']['from'] == 'adjusted'              # yellow on white is made darker
    assert abs(palettes.hls(found['on_light']['accent']['hex'])[0] - palettes.hls('#ffd100')[0]) < 0.02   # same hue


def test_a_red_brand_gets_another_alarm_colour():
    def from_red(brand):
        hue = palettes.hls(palettes.full(colours(brand))['on_dark']['alarm']['hex'])[0]
        return min(hue, 1 - hue)
    assert from_red('#e60012') > 0.05          # amber: a red alarm would look like the brand
    assert from_red('#0068b5') < 0.02          # red


def test_scale_runs_light_to_dark_in_one_hue():
    steps = palettes.scale('#0068b5')
    assert list(steps) == ['50', '100', '200', '300', '400', '500', '600', '700', '800', '900']
    lights = [palettes.luminance(value) for value in steps.values()]
    assert lights == sorted(lights, reverse=True)


def test_near_twins_of_a_logo_count_as_one_colour():
    assert palettes.merged([('#fbd914', 0.46), ('#0058ab', 0.32), ('#0058a3', 0.21)]) == [('#0058ab', 0.53), ('#fbd914', 0.46)]


def test_tints_and_near_blacks_are_not_other_brand_colours():
    found = palettes.full(colours('#3e31fa', '#dee5fd', '#14142b', '#fbd914'))
    assert [c['hex'] for c in found['secondary']] == ['#fbd914']
