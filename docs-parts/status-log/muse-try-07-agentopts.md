date: 2026-12-17
pr: none
what: Muse Code try 7, step 12: the rest of the agent options (Opt-1, Opt-5 to Opt-8)
tests: python3 -m unittest tests.test_muse_try_07_agentopts

Nine optional keys on an agent entry, each refused on the wrong platform and on
bad values, with the argv unchanged byte for byte when they are absent. A
Claude agent and a Muse agent that set every key for their platform now carry
the new flags before the prompt, which stays last: the budget cap, the system
text read at launch, the extra folders, the tool allow and deny lists and the
JSON schema inline on the Claude side, and the images, the permission profile
and the schema as a temp file on the Muse side. A fake helper answering JSON
parses to exactly the rows the same content in pipe text gives, for the saved
real vote replies and the saved real gaps reply, and a non-JSON answer still
parses as pipe text. The flag names and value words come from the installed
`muse exec --help` and `claude --help`, never from memory; Muse lists no
system prompt flag and no fixed profile words, which the report says plainly.

It is like giving each of two couriers only the parcels addressed to them:
every new parcel is checked at the door, refused at the wrong door, and the
round they already ran keeps exactly the same route when no parcel is added.
