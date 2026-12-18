date: 2026-12-19
pr: none
what: a design page for a UI workflow with five free design tools as helpers, no code
tests: none (a docs page), the docs guards pass

The guide's row G-0329 asked for a UI workflow that uses the same goal creation path and the same shadow mode path as every other goal, with five free design tools as extra helpers. This change writes the design first and builds nothing. The page says where each tool fits: Stitch for screens, v0 for a React component, Lovable for a prototype and Canva for image assets. Gamma makes slides only, so it is out of scope. A goal of kind ui gets an acceptance list at creation, and the build is tested against it with screenshots at three widths and an accessibility scan. The two panel judges stay the existing command line helpers, because a tool that made a screen must not vote on it. The owner decided that sign in and limited credits are already handled: a tool is signed in through its signed in command line route and the login copy, and running out of credits is a usage limit handled by the existing usage limit path, so there are no per tool budget rows. Every vendor number on the page is unverified and no real tool was called.
