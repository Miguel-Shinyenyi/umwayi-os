section: Users and user accounts
title: Accounts pages are plain HTML and JS with one escaper and one fetch caller
number: 520

Part 11 of the users and user accounts module is the folder `accounts-ui/`: plain HTML and JS with no build step, no outside library, and no framework. Six pages call parts 1 to 9 through the part 10 routes and hold no account logic of their own. All render output passes through one `esc()` function, and `api()` is the only caller of `fetch`. A page that gets 401 goes to `index.html`, and admin pages show a fixed refusal text on 403.

- The pages never see another user's data because they only show what the routes return, and every value they put in HTML is escaped by the one `esc()` function.
- The Google sign-in script URL is a constant. The client id comes from a `<meta name="client-id">` tag the server fills, and the repository file holds the word `CLIENT_ID_HERE`.
- The chat page polls `GET chat?after=N` every 5 seconds while visible and stops when hidden, so polling never runs in a background tab.
- No page holds a secret or a token. A guard test fails on a secret shape, on an `innerHTML` assignment that does not pass `esc(` or a render function, on an inline `on...` handler, on an inline script block, and on `eval`.
- Every path passed to `api(` exists in the route table of `docs/accounts-routes.md`, checked by parsing the markdown table with `{x}` as wildcards.
