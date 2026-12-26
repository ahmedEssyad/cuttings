# Cuttings

**Ask Claude for anything you need from the web. Get the files, and where they came from.** A research desk for Claude:
it finds, reads, checks, downloads and organises pictures, videos, news and posts, for a video, an article, a story you
follow or a question you have.

- [Installation](installation.md)
- [The tools (MCP server)](mcp.md) and [how they work inside](mcp-internals.md)
- [Architecture](architecture.md)

## The commands

Four commands work without Claude:

- [`cuttings-images`](usage.md): search Google Images and download ([arguments](arguments.md), [examples](examples.md))
- [`cuttings-videos`](videos.md): search Google Videos and download
- [`cuttings-news`](news.md): search Google News and save the articles as screenshots
- [`cuttings-capture`](screenshots.md): screenshots of posts and pages

[Languages and countries](languages.md) and [troubleshooting](troubleshooting.md) apply to all of them.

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

Part of the code comes from [google-images-download](https://github.com/hardikvasa/google-images-download) by Hardik Vasa and its contributors (MIT).
