# Browser mode benchmark

- Date: 2026-11-24T13:20:47
- OS: macOS-15.7.2-x86_64-i386-64bit-Mach-O
- Chrome: Google Chrome 158.0.8127.37

## Start and focus

| Mode | Start (s) | Took focus at start | Took focus during pages |
|---|---|---|---|
| visible | 1.2 (1.24-1.56) | 3 of 3 | 9 of 9 |
| headless-honest | 1.1 (1.12-1.27) | 0 of 3 | 0 of 9 |
| headless-disguised | 1.2 (1.17-1.22) | 0 of 3 | 0 of 9 |
| minimized | 1.9 (1.8-1.93) | 3 of 3 | 8 of 9 |
| offscreen | 1.7 (1.69-1.77) | 3 of 3 | 6 of 9 |

## Rendering (median, range over rounds)

Diff vs visible: mean absolute pixel difference (0-255) of the top 4000 px, against the visible mode's screenshot of the same page and round. For the visible rows it is the noise floor: visible against visible in another round (how much the page itself changes).

| Mode | Page | Errors | Page in view | Lazy images loaded | Height | Seconds | Detail | Diff vs visible | Other |
|---|---|---|---|---|---|---|---|---|---|
| visible | article | 0 | 3 of 3 | 100 (100-100)% | 19325 (19325-19325) | 11.2 (11.1-11.3) | 25.3 (25.3-25.3) | noise 0 (0-0) | quote highlighted 3 of 3 |
| visible | news-home | 0 | 3 of 3 | 100 (100-100)% | 6560 (6560-6725) | 6.2 (6.1-6.8) | 70.6 (68.3-71) | noise 15.3 (10.8-19.9) |  |
| visible | social-post | 0 | 3 of 3 | - | - | 3.8 (3.7-3.8) | 71.1 (71.1-71.1) | noise 0 (0-0) | post found 3 of 3 |
| headless-honest | article | 0 | 3 of 3 | 100 (100-100)% | 19329 (19329-19329) | 11.2 (11.1-11.2) | 25.5 (25.5-25.5) | 1.4 (1.4-1.4) | quote highlighted 3 of 3 |
| headless-honest | news-home | 0 | 3 of 3 | 100 (100-100)% | 6557 (6525-6557) | 5.9 (5.7-5.9) | 67.3 (67.3-72.4) | 10.7 (5.4-40.2) |  |
| headless-honest | social-post | 0 | 3 of 3 | - | - | 17.8 (17.7-18.3) | - | - | post found 0 of 3 |
| headless-disguised | article | 0 | 3 of 3 | 100 (100-100)% | 19329 (19329-19329) | 11.3 (11.2-11.3) | 25.5 (25.5-25.5) | 1.4 (1.4-1.4) | quote highlighted 3 of 3 |
| headless-disguised | news-home | 0 | 3 of 3 | 100 (100-100)% | 6557 (6525-6557) | 6.1 (6-6.2) | 73.4 (67.3-74) | 19.9 (10.6-23.1) |  |
| headless-disguised | social-post | 0 | 3 of 3 | - | - | 3.6 (3.6-3.7) | 71 (71-71) | 0.7 (0.7-0.8) | post found 3 of 3 |
| minimized | article | 0 | 0 of 3 | 12 (12-12)% | 20080 (20080-20080) | 11.6 (11.3-11.6) | 17.6 (17.6-17.6) | 1.7 (1.6-1.7) | quote highlighted 3 of 3 |
| minimized | news-home | 0 | 0 of 3 | 64 (64-64)% | 6545 (6545-6545) | 5.4 (5.3-5.4) | 15.2 (15.2-15.2) | 50.6 (43-54.6) |  |
| minimized | social-post | 0 | 0 of 3 | - | - | 18.6 (18.3-19.4) | - | - | post found 0 of 3 |
| offscreen | article | 0 | 3 of 3 | 100 (100-100)% | 19325 (19325-19325) | 11.2 (11-11.3) | 25.3 (25.3-25.3) | 0 (0-0) | quote highlighted 3 of 3 |
| offscreen | news-home | 0 | 3 of 3 | 100 (100-100)% | 6560 (6560-6560) | 6.2 (6-6.3) | 66.5 (66.5-69.7) | 7.8 (3-12) |  |
| offscreen | social-post | 0 | 3 of 3 | - | - | 3.6 (3.4-3.8) | 71.1 (71.1-71.1) | 0 (0-0) | post found 3 of 3 |

## Google image searches

| Mode | Results | CAPTCHAs | Not run | Seconds | Says headless |
|---|---|---|---|---|---|
| visible | 3 of 3 searches (median 84 (68-89) images) | 0 | 0 | 6.8 (6.8-6.9) | False |
| headless-honest | 3 of 3 searches (median 74 (68-90) images) | 0 | 0 | 6.8 (6.3-6.8) | True |
| headless-disguised | 3 of 3 searches (median 87 (82-93) images) | 0 | 0 | 6.3 (5.9-6.8) | False |
| offscreen | 3 of 3 searches (median 90 (87-96) images) | 0 | 0 | 6.8 (6-6.8) | False |

Small samples: Google results depend on the network, the account and the time of day. Run again on other days and networks before generalising.
