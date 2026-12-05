import json
from unittest.mock import patch
from servicos.email_service import _enviar

@patch.dict("os.environ", {"BREVO_API_KEY": "test-key", "BREVO_SENDER_EMAIL": "sender@example.test", "BREVO_SENDER_NAME": "SOS Virtual"})
@patch("servicos.email_service.urllib.request.urlopen")
def test_brevo_request(send):
    _enviar("recipient@example.test", "Reset", "Test link")
    req = send.call_args.args[0]
    assert req.full_url == "https://api.brevo.com/v3/smtp/email"
    assert req.get_method() == "POST"
    assert req.get_header("Api-key") == "test-key"
    payload = json.loads(req.data)
    assert payload["to"] == [{"email": "recipient@example.test"}]
    assert payload["sender"]["email"] == "sender@example.test"
    assert payload["textContent"] == "Test link"

@patch.dict("os.environ", {"BREVO_API_KEY": "test-key", "BREVO_SENDER_EMAIL": ""})
@patch("servicos.email_service.urllib.request.urlopen")
def test_brevo_missing_sender(send):
    _enviar("recipient@example.test", "Reset", "Test link")
    send.assert_not_called()
