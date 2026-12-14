from unittest import TestCase
from omega.redaction import looks_sensitive

SECRETS=['ghp_'+'a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8',
         'aws key AKIA'+'IOSFODNN7EXAMPLE',
         'stripe sk_live_'+'4eC39HqLyjWDarjtT1zdp7dc',
         'OPENAI sk-proj-'+'abcdefghijklmnopqrstuvwx',
         'slack xoxb-'+'1234567890-abcdefghij',
         'jwt eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.sig',
         '-----BEGIN RSA '+'PRIVATE KEY-----',
         'Authorization: Bearer abcdef0123456789abcdef',
         'password=synthetic',
         'client_secret: "9f8e7d6c5b4a3210"',
         # Caught by the original screen; must stay caught (independent review, 14 Dec 2026).
         'password=hunter2','password: 1234','PASSWORD="correct horse battery staple"',
         'api_key=YourCompanyProd8f7a9b','password=xxxSecret99','DB_PASSWORD=p@ss;word123',
         'my_sk-'+'abcdefghijklmnopqrstu','{"password": "hunter22"}','google AIza'+'SyA1234567890abcdefghijklmnopqrstuv']
BENIGN=['Summarise RFC 6750 bearer tokens',
        'Write docs: set API_KEY = your key',
        'Use api_key = os.environ["KEY"] to read it',
        'Set password: in the form label',
        'Explain the access_token=... query param',
        'api_key: <YOUR_KEY_HERE>',
        'The sk- prefix identifies keys']

class Secrets(TestCase):
    def test_known_shapes_detected(self):
        self.assertEqual([],[s for s in SECRETS if not looks_sensitive(s)])
    def test_benign_phrases_pass(self):
        self.assertEqual([],[s for s in BENIGN if looks_sensitive(s)])
