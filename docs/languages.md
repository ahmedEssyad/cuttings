# Languages & Countries

[Documentation Homepage](index.md) | [GitHub Repository](https://github.com/ahmedEssyad/cuttings)

Every search command takes `--language` and `--country`:

```bash
cuttings-images -k "voiture électrique" -l 10 --language fr --country FR
cuttings-news   -k "nvidia" --language ar --country MR
cuttings-videos -k "nvidia" --short --language Spanish
cuttings-capture "https://www.facebook.com/" --full_page --language fr
```

- `--language` takes a code (`fr`, `ar`, `zh-CN`) or an English name (`French`, `Arabic`,
  `Chinese (Simplified)`). It asks Google for results in that language (`lr`) and sets Google's own
  language (`hl`). Chrome also asks websites for pages in that language, so sites with several languages
  (Facebook, many news sites) show it in screenshots.
- `--country` takes a two-letter country code (`US`, `FR`, `MA`, `EG`, `MR`, ...) and shows results as seen
  from that country (`gl`). It does not limit results to sites from that country: Google's `cr` setting for
  that emptied the Videos tab and had no effect on News, so it is not used.

Live results for "nvidia" (November 2026): News in Arabic with `--country MR` gave 6 of 8 headlines in Arabic;
News with `--language French` 7 of 8 in French; short videos in Spanish 6 of 8 in Spanish.

On the regular Videos tab, the language filter is strict: few videos may match. Without `--language`
there, `--country` alone changes little.

## Languages

"Results" means Google can limit results to the language. For the others, only Google's own language is
set, which still favours results in that language.

| Language | Code | Results |
|----------|------|---------|
| Afrikaans | `af` | interface only |
| Albanian | `sq` | interface only |
| Amharic | `am` | interface only |
| Arabic | `ar` | yes |
| Armenian | `hy` | interface only |
| Azerbaijani | `az` | interface only |
| Belarusian | `be` | interface only |
| Bengali | `bn` | interface only |
| Bosnian | `bs` | interface only |
| Bulgarian | `bg` | yes |
| Burmese | `my` | interface only |
| Catalan | `ca` | yes |
| Chinese (Simplified) | `zh-CN` | yes |
| Chinese (Traditional) | `zh-TW` | yes |
| Croatian | `hr` | yes |
| Czech | `cs` | yes |
| Danish | `da` | yes |
| Dutch | `nl` | yes |
| English | `en` | yes |
| Estonian | `et` | yes |
| Filipino | `tl` | interface only |
| Finnish | `fi` | yes |
| French | `fr` | yes |
| Georgian | `ka` | interface only |
| German | `de` | yes |
| Greek | `el` | yes |
| Gujarati | `gu` | interface only |
| Hausa | `ha` | interface only |
| Hebrew | `iw` | yes |
| Hindi | `hi` | interface only |
| Hungarian | `hu` | yes |
| Icelandic | `is` | yes |
| Indonesian | `id` | yes |
| Italian | `it` | yes |
| Japanese | `ja` | yes |
| Kannada | `kn` | interface only |
| Kazakh | `kk` | interface only |
| Khmer | `km` | interface only |
| Korean | `ko` | yes |
| Latvian | `lv` | yes |
| Lithuanian | `lt` | yes |
| Macedonian | `mk` | interface only |
| Malay | `ms` | interface only |
| Malayalam | `ml` | interface only |
| Marathi | `mr` | interface only |
| Nepali | `ne` | interface only |
| Norwegian | `no` | yes |
| Persian | `fa` | interface only |
| Polish | `pl` | yes |
| Portuguese | `pt` | yes |
| Punjabi | `pa` | interface only |
| Romanian | `ro` | yes |
| Russian | `ru` | yes |
| Serbian | `sr` | yes |
| Sinhala | `si` | interface only |
| Slovak | `sk` | yes |
| Slovenian | `sl` | yes |
| Somali | `so` | interface only |
| Spanish | `es` | yes |
| Swahili | `sw` | interface only |
| Swedish | `sv` | yes |
| Tamil | `ta` | interface only |
| Telugu | `te` | interface only |
| Thai | `th` | interface only |
| Turkish | `tr` | yes |
| Ukrainian | `uk` | interface only |
| Urdu | `ur` | interface only |
| Uzbek | `uz` | interface only |
| Vietnamese | `vi` | interface only |
| Yoruba | `yo` | interface only |
