# Cuttings

**Ask Claude for anything you need from the web. Get the files, and where they came from.**

Cuttings gives [Claude](https://claude.com/claude-code) a research desk: 57 tools to find, watch, read, check, download
and organise pictures, videos, news and posts. You ask in your own words, and Claude picks the tools.

## Things you can ask

**Keep up with what is new**

> What are the biggest product launch videos this week? Download the best five.

> What is happening in AI today? Group it by story and tell me which outlet had it first.

> Show me NASA's latest posts on X, and save the pictures.

**Make a video**

> Here is my script. Get me footage, pictures and headlines for every line.

> Find the moment in this two-hour talk where he mentions the price, and cut it as a vertical clip.

> How did other creators tell this story? Show me how their videos open.

**Write an article**

> Here is my article. Find pictures to publish with it.

> Highlight this sentence on the page and give me the shot.

**Understand a story**

> How did this story develop since 2019? Who said what, and who changed their mind?

> Put everything we found on one page I can open.

**Check before you publish**

> Where does this photo come from? Is there a larger copy?

> Three outlets give three different figures. Who says what?

**Collect material**

> Get this company's logo, its colours and its official photos.

> Save every picture, video or PDF on this page.

> Chart Nvidia's share price for the last year.

These are examples, not modes. Mix them, or ask for something else: any subject, in many languages.

## Everything keeps its source

Whatever you ask for lands in a project folder on your computer, and each file is recorded with the page it came from,
its author and date when they are known, and what is known about its rights. The credits are ready to paste.

For a script or an article, Claude can go all the way to a **source pack**: it searches line by line, opens a page where
you choose, and builds a folder you can hand to a client or an editor.

```
source-pack/
  index.html        each section with its pictures, sources, rights and what is still missing
  media/            the files
  sources.csv       where each one came from
  credits.txt       ready to paste
  fact_sheet.md     the figures and their sources
```

A line is only called *ready* when its pictures were checked and its figures have a source.

## Install

You need a Mac or Linux computer, [Google Chrome](https://www.google.com/chrome/) and
[Claude Code](https://claude.com/claude-code).

```bash
curl -LsSf https://raw.githubusercontent.com/ahmedEssyad/cuttings/main/install.sh | sh
```

It installs into `~/.cuttings`, with its own Python, and connects Cuttings to Claude Code. Run it again to update.

Start a new Claude Code session and ask it to run `health_check`: it says what works on your computer.

Optional, for video clips and transcripts (macOS): `brew install ffmpeg whisper-cpp`, and a model as described in
[docs/mcp.md](https://github.com/ahmedEssyad/cuttings/blob/main/docs/mcp.md).

Cuttings is made for macOS and Claude Code. On Linux, Google runs without the shared hidden browser, and the text in
pictures is not read. Windows is not tested.

## The tools

All 57 are described in [docs/mcp.md](https://github.com/ahmedEssyad/cuttings/blob/main/docs/mcp.md):

- **Find:** Google Images, Videos and News, Wikimedia Commons, official sites and channels, posts on X, TikTok and
  Facebook
- **Read and capture:** articles, screenshots, highlighted quotes, headline cards
- **Video:** download, transcribe on your computer, find the moment something is said, cut clips
- **Understand:** a story over time, who said what and when, one page with all of it
- **Check:** what a picture really shows, where it first appeared, every figure against its source
- **Hand over:** the source pack for a client, the full research folder for an editor

Four commands also work without Claude: `cuttings-images`, `cuttings-videos`, `cuttings-news` and `cuttings-capture`.

## Before you use it

- **It runs on your computer**, with your Chrome. There is no Cuttings server and no usage tracking.
- **Finding a picture does not give you the right to publish it.** Cuttings records where each one came from and what
  is known about its rights; "unknown" means ask.
- **CAPTCHAs are yours to solve.** The window opens and the tool waits. All Google requests on the computer go through
  one queue: 5 seconds apart, 200 an hour at most.
- **Sites have their own rules.** Google, YouTube, X, Facebook and others limit automated access in their terms, and
  Chrome is started so that it does not announce that it is automated. When YouTube refuses a video, the download is
  tried again with the cookies of the tool's own Chrome (`CUTTINGS_YTDLP_COOKIES=0` turns that off). You decide whether
  your use is allowed.
- **X and Facebook are optional.** You sign in by hand, with an account made for the tool, never your own. It only
  reads; it does not post, like, follow or message. The site may still restrict the account.
- **No face recognition.** The do-not-show list matches names in text only.

## Contributing

See [CONTRIBUTING.md](https://github.com/ahmedEssyad/cuttings/blob/main/CONTRIBUTING.md). Report security problems as described in [SECURITY.md](https://github.com/ahmedEssyad/cuttings/blob/main/SECURITY.md).

## Licence

[MIT](https://github.com/ahmedEssyad/cuttings/blob/main/Licence.txt). Part of the code comes from [google-images-download](https://github.com/hardikvasa/google-images-download) by Hardik Vasa and its contributors (MIT).
