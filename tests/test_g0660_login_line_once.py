"""G-0660 (e2e30 read1 #16): the line `login files on the private Volume ...` was printed twice, 6 s apart, with the same words. The second
print (after the files are installed) is said only when it differs from the first. Fakes only."""
import unittest

from deploy import container


class LoginLine(unittest.TestCase):
    def test_a_repeat_with_the_same_words_is_not_said_again(self):
        said = []
        text = "project p: login files: claude present."
        memo = {}
        container.say_changed(said.append, memo, "logins", text)
        container.say_changed(said.append, memo, "logins", text)
        container.say_changed(said.append, memo, "logins", text + " codex absent.")
        self.assertEqual(said, [text, text + " codex absent."])
