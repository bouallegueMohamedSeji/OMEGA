import re
from unittest import TestCase
from omega import config,controller,messages

class Messages(TestCase):
    def codes(self):
        found=set(controller.RESOURCE|controller.REJECTED)
        for f in (config.ROOT/'omega').rglob('*.py'):
            found|=set(re.findall(r"Blocked\('([^']+)'\)",f.read_text(encoding='utf-8')))
        return found
    def test_every_user_visible_code_has_plain_text(self):
        self.assertEqual(set(),self.codes()-set(messages.M))
    def test_messages_are_short(self):
        self.assertEqual([],[k for k,(text,_,_) in messages.M.items() if len(text.split())>12])
