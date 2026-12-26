# Troubleshooting

**With Claude**, start with `health_check`: it says what works, what does not and why.

**Google shows a CAPTCHA.** Solve it in the window that opened, then ask again. With a command, add
`--show_browser --chrome_profile ~/.cuttings/chrome-profile` so the solved check is remembered.

**"cannot find Chrome binary".** Install [Google Chrome](https://www.google.com/chrome/).

**0 images downloaded.** Check the connection, then run again with `--show_browser` to see the page. Google changes its
pages often: when a search that worked stops finding anything, please
[open an issue](https://github.com/ahmedEssyad/cuttings/issues) with the command and its output.

**A video site refuses the download.** Update yt-dlp first, since sites change often:
run the [install command](installation.md) again.

**SSL: CERTIFICATE_VERIFY_FAILED on a Mac.** Run `Install Certificates.command` in `/Applications/Python 3.x/`.
