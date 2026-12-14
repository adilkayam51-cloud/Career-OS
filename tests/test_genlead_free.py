from src.genlead_free import discover, screen
from unittest.mock import patch

def test_public_extraction():
    entry={"url":"https://fixture.example/careers","employer":"fixture.example","lane":"geo","role":"BDM","access_permitted":True}
    def fetch(url):
        if url.endswith("robots.txt"):
            return "User-agent: *\nDisallow: /private"
        return '<a href="mailto:careers@fixture.example">Apply</a> sales <script>hr@fixture.example</script> jobs@other.example'
    with patch("src.genlead_free.time.sleep"):
        contacts=discover(entry,fetch)
    assert len(contacts)==1
    assert contacts[0].email=="careers@fixture.example"
    assert screen(contacts[0],{})[0]=="pending"
    assert screen(contacts[0],{"employers":["fixture.example"]})[0]=="rejected"

def test_disallowed_source():
    import pytest
    entry={"url":"https://fixture.example/private","employer":"fixture.example","lane":"geo","access_permitted":True}
    with pytest.raises(PermissionError):
        discover(entry,lambda url:"User-agent: *\nDisallow: /private")

def test_permission_required():
    import pytest
    with pytest.raises(ValueError):
        discover({"access_permitted":False},lambda url: "")
