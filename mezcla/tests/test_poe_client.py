#! /usr/bin/env python3
#
# Test(s) for ../poe_client.py
#
# Notes:
# - This can be run as follows (e.g., from root of repo):
#   $ pytest ./mezcla/tests/test_poe_client.py
# - The image generation tests were added via Claude Code using Claude Fable 5.2.
#

"""Tests for poe_client module"""

# Standard modules
import base64
import os
import subprocess
import sys
from unittest.mock import Mock

# Installed modules
import pytest

# Local modules
from mezcla import debug
## TODO: from mezcla import glue_helpers as gh
from mezcla.my_regex import my_re
from mezcla import system
from mezcla.unittest_wrapper import TestWrapper, invoke_tests
from mezcla.tests.common_module import SKIP_TBD_TESTS, SKIP_TBD_REASON

# Note: Two references are used for the module to be tested:
#    THE_MODULE:               module object (e.g., <module 'mezcla.main' ...>)
#    TestIt.script_module:     dotted module path (e.g., "mezcla.main")
THE_MODULE = None
try:
    import mezcla.poe_client as THE_MODULE
except:
    system.print_exception_info("poe_client import") 
## 
## TODO: make sure import above syntactically valid
#
# Note: sanity test for customization (TODO: remove if desired)
if not my_re.search(r"\btemplate.py$", __file__):
    debug.assertion("mezcla.template" not in str(THE_MODULE))

# Constants
NO_POE_API = not THE_MODULE.POE_API
NO_POE_REASON = "POE_API not set"

#------------------------------------------------------------------------

class TestIt(TestWrapper):
    """Class for command-line based testcase definition"""
    # note: script_module used in argument parsing sanity check (e.g., --help)
    script_module = TestWrapper.get_testing_module_name(__file__, THE_MODULE)
    poe_model = THE_MODULE.POE_MODEL or "o4-mini"

    @pytest.mark.skipif(NO_POE_API, reason=NO_POE_REASON)
    @pytest.mark.xfail                   # TODO: remove xfail
    def test_01_list_models(self):
        """Tests run_script w/ --list-models"""
        # Warning: see notes above about potential issues with run_script-based tests.
        debug.trace(4, f"TestIt.test_01_list_models(); self={self}")
        output = self.run_script(options="--list-models").strip().lower()
        self.do_assert(my_re.search(r"gpt-4.1", output))
        return

    @pytest.mark.skipif(NO_POE_API, reason=NO_POE_REASON)
    @pytest.mark.xfail                   # TODO: remove xfail
    def test_02_color_question(self):
        """Test for simple what-is-color questions"""
        debug.trace(4, f"TestIt.test_02_color_question(); self={self}")
        ## OLD: poe = THE_MODULE.POEClient(model="o4-mini")
        poe = THE_MODULE.POEClient(model=self.poe_model)
        self.do_assert("red" in poe.ask("What is the color of blood?").lower())
        return

    @pytest.mark.skipif(NO_POE_API, reason=NO_POE_REASON)
    @pytest.mark.skipif(SKIP_TBD_TESTS, reason=SKIP_TBD_REASON)
    @pytest.mark.xfail                   # TODO: remove xfail
    def test_03_expression_evaluation(self):
        """Test out expression evaluation via funciton calling"""
        # Note: you might need to disable tracing during setUp (see notes above).
        debug.trace(4, f"TestIt.test_03_expression_evaluation(); self={self}")
        ## OLD: poe = THE_MODULE.POEClient(model="o4-mini")
        poe = THE_MODULE.POEClient(model=self.poe_model)
        poe.call_function("evaluate", {"expression": "2 + 2"},
                           model="fubar")
        captured = self.get_stderr()
        my_re.search("error.*model", captured.lower())
        return

    @pytest.mark.xfail                   # TODO: remove xfail
    def test_04_extract_image_urls(self):
        """Test extraction of image links from response text of image bot"""
        debug.trace(4, f"TestIt.test_04_extract_image_urls(); self={self}")
        url = "https://cdn.example.com/image/abc?w=8&h=8"
        self.do_assert(THE_MODULE.extract_image_urls(f"![a fox]({url})\n\n{url}") == [url])
        self.do_assert(THE_MODULE.extract_image_urls(f"See {url}, etc.") == [url])
        ## OLD: self.do_assert(THE_MODULE.extract_image_urls("Sorry, no can do") == [])
        self.do_assert(not THE_MODULE.extract_image_urls("Sorry, no can do"))
        ## OLD: self.do_assert(THE_MODULE.extract_image_urls(None) == [])
        self.do_assert(not THE_MODULE.extract_image_urls(None))
        return

    @pytest.mark.xfail                   # TODO: remove xfail
    def test_05_generate_image_request(self):
        """Test image generation request format and result decoding, without network access"""
        debug.trace(4, f"TestIt.test_05_generate_image_request(); self={self}")
        poe = THE_MODULE.POEClient(api_key="mock-key")
        url = "https://cdn.example.com/image/abc"
        requests = []
        response = {"choices": [{"message": {"content": f"![fox]({url})\n\n{url}"}}]}
        self.monkeypatch.setattr(
            poe, "_send_request",
            lambda endpoint, payload=None, **kwargs: (requests.append((endpoint, payload)) or response))
        self.monkeypatch.setattr(poe, "download_image", lambda url, timeout=None: b"image-data")
        images = poe.generate_image("a fox", model="mock-bot", image_b64="aW1hZ2U=",
                                     quality="high", aspect_ratio="16:9")
        self.do_assert([base64.b64decode(image) for image in images] == [b"image-data"])
        (endpoint, payload) = requests[0]
        self.do_assert(endpoint == "chat/completions")
        self.do_assert((payload["model"] == "mock-bot")
                       and (payload["aspect_ratio"] == "16:9")
                       and (payload["quality"] == "high"))
        self.do_assert(not payload["stream"])
        content = payload["messages"][0]["content"]
        self.do_assert(content[0] == {"type": "text", "text": "a fox"})
        self.do_assert(content[1]["image_url"]["url"] == "data:image/png;base64,aW1hZ2U=")
        poe.generate_image("a fox", model="mock-bot")
        self.do_assert(requests[1][1]["quality"] == THE_MODULE.POE_IMAGE_QUALITY)
        return

    @pytest.mark.skipif(NO_POE_API, reason=NO_POE_REASON)
    @pytest.mark.xfail                   # TODO: remove xfail
    def test_06_generate_image_file(self):
        """Tests run_script w/ --image-file using actual image bot (n.b., billed)"""
        debug.trace(4, f"TestIt.test_06_generate_image_file(); self={self}")
        image_file = self.get_temp_file() + ".jpg"
        output = self.run_script(options=f"--command 'watercolor of a lighthouse' --image-file {image_file}")
        self.do_assert(my_re.search(r"Image: \S+.jpg", output))
        self.do_assert(system.file_exists(image_file))
        return

    ## TODO: test for image generation based on input image

#------------------------------------------------------------------------

@pytest.mark.parametrize(
    "poe_key,openai_key,provider,expected",
    [("", "", "", "poe"),
     ("", "openai-key", "", "openai"),
     ("poe-key", "openai-key", "", "poe"),
     ("poe-key", "openai-key", "openai", "openai")])
def test_provider_selection(poe_key, openai_key, provider, expected):
    """Select the provider from available keys or an explicit setting."""
    env = os.environ.copy()
    for name in ("POE_API", "OPENAI_API_KEY", "POE_PROVIDER"):
        env.pop(name, None)
    if poe_key:
        env["POE_API"] = poe_key
    if openai_key:
        env["OPENAI_API_KEY"] = openai_key
    if provider:
        env["POE_PROVIDER"] = provider
    result = subprocess.run(
        [sys.executable, "-c",
         "from mezcla.poe_client import POEClient; print(POEClient().provider)"],
        env=env, capture_output=True, text=True, check=True)
    assert result.stdout.strip() == expected


def test_openai_chat(monkeypatch, capsys):
    """Send ordinary chat to OpenAI using its key and model."""
    monkeypatch.setattr(THE_MODULE, "OPENAI_API_KEY", "openai-key")
    monkeypatch.setattr(THE_MODULE, "OPENAI_URL", "https://api.openai.com/v1")
    monkeypatch.setattr(THE_MODULE, "OPENAI_MODEL", "gpt-4.1-mini")
    monkeypatch.setattr(THE_MODULE.debug, "trace_level", 5)
    response = Mock()
    response.json.return_value = {"choices": [{"message": {"content": "hello"}}]}
    post = Mock(return_value=response)
    monkeypatch.setattr(THE_MODULE.requests, "post", post)
    client = THE_MODULE.POEClient(provider="openai", timeout=42)
    assert client.ask("hi") == "hello"
    args, kwargs = post.call_args
    assert args == ("https://api.openai.com/v1/chat/completions",)
    assert kwargs["headers"]["Authorization"] == "Bearer openai-key"
    assert kwargs["json"]["model"] == THE_MODULE.OPENAI_MODEL
    assert kwargs["json"]["messages"] == [{"role": "user", "content": "hi"}]
    assert kwargs["timeout"] == 42
    trace = capsys.readouterr().err
    assert "in _send_request: endpoint='chat/completions'" in trace
    assert "timeout=42" in trace


def test_openai_image_generation(monkeypatch):
    """Generate and edit images using OpenAI's image endpoints."""
    monkeypatch.setattr(THE_MODULE, "OPENAI_IMAGE_MODEL", "gpt-image-2")
    monkeypatch.setattr(THE_MODULE, "OPENAI_IMAGE_QUALITY", "low")
    client = THE_MODULE.POEClient(provider="openai", api_key="mock-key")
    send = Mock(return_value={"data": [{"b64_json": "aW1hZ2U="}]})
    monkeypatch.setattr(client, "_send_request", send)
    assert client.generate_image("a fox", timeout=71) == ["aW1hZ2U="]
    send.assert_called_with(
        "images/generations",
        {"model": THE_MODULE.OPENAI_IMAGE_MODEL, "prompt": "a fox", "quality": "low"},
        timeout=71)
    assert client.generate_image("edit", image_b64="data:image/jpeg;base64,aW1hZ2U=",
                                 quality="high", size="1024x1024") == ["aW1hZ2U="]
    send.assert_called_with(
        "images/edits",
        {"model": THE_MODULE.OPENAI_IMAGE_MODEL, "prompt": "edit", "quality": "high",
         "size": "1024x1024", "images": [{"image_url": "data:image/jpeg;base64,aW1hZ2U="}]},
        timeout=THE_MODULE.POE_IMAGE_TIMEOUT)
    client.generate_image("edit", image_b64="aW1hZ2U=")
    assert send.call_args.args[1]["images"] == [{"image_url": "data:image/png;base64,aW1hZ2U="}]


@pytest.mark.parametrize("response", [{}, {"data": []}, {"data": [{}]}, {"data": None}])
def test_openai_image_invalid_response(monkeypatch, response):
    """Reject missing image data instead of reporting success."""
    client = THE_MODULE.POEClient(provider="openai", api_key="mock-key")
    monkeypatch.setattr(client, "_send_request", Mock(return_value=response))
    with pytest.raises(RuntimeError, match="Unexpected OpenAI image response"):
        client.generate_image("a fox")


def test_poe_image_request_trace(monkeypatch, capsys):
    """Retain the Poe request trace and show the effective timeout."""
    monkeypatch.setattr(THE_MODULE, "POE_IMAGE_MODEL", "GPT-Image-2")
    monkeypatch.setattr(THE_MODULE, "POE_IMAGE_QUALITY", "low")
    monkeypatch.setattr(THE_MODULE, "POE_URL", "https://api.poe.com/v1")
    monkeypatch.setattr(THE_MODULE.debug, "trace_level", 5)
    response = Mock()
    response.json.return_value = {
        "choices": [{"message": {"content": "![fox](https://example.com/fox.png)"}}]}
    post = Mock(return_value=response)
    monkeypatch.setattr(THE_MODULE.requests, "post", post)
    client = THE_MODULE.POEClient(provider="poe", api_key="mock-key")
    monkeypatch.setattr(client, "download_image", Mock(return_value=b"image"))
    prompt = "Taxco de Alarc\u00f3n panorama"
    assert client.generate_image(prompt, timeout=75) == [base64.b64encode(b"image").decode()]
    args, kwargs = post.call_args
    assert args == ("https://api.poe.com/v1/chat/completions",)
    assert kwargs["json"] == {"model": "GPT-Image-2",
                              "messages": [{"role": "user", "content": prompt}],
                              "stream": False, "quality": "low"}
    assert kwargs["timeout"] == 75
    trace = capsys.readouterr().err
    assert "in _send_request: endpoint='chat/completions'" in trace
    assert prompt in trace
    assert "'quality': 'low'" in trace
    assert "method='POST'" in trace
    assert "timeout=75" in trace


def test_openai_cli(monkeypatch, capsys):
    """Use the OpenAI key for the existing image-file command."""
    monkeypatch.setattr(THE_MODULE, "POE_PROVIDER", "openai")
    monkeypatch.setattr(THE_MODULE, "OPENAI_API_KEY", "openai-key")
    monkeypatch.setattr(THE_MODULE, "OPENAI_IMAGE_MODEL", "gpt-image-2")
    monkeypatch.setattr(THE_MODULE, "OPENAI_IMAGE_QUALITY", "low")
    monkeypatch.setattr(sys, "argv", ["poe_client.py", "--command", "a fox",
                                      "--image-file", "fox.png"])
    send = Mock(return_value={"data": [{"b64_json": "aW1hZ2U="}]})
    monkeypatch.setattr(THE_MODULE.POEClient, "_send_request", send)
    write = Mock()
    monkeypatch.setattr(THE_MODULE.system, "write_binary_file", write)
    THE_MODULE.main()
    send.assert_called_once_with(
        "images/generations",
        {"model": "gpt-image-2", "prompt": "a fox", "quality": "low"},
        timeout=THE_MODULE.POE_IMAGE_TIMEOUT)
    write.assert_called_once_with("fox.png", b"image")
    assert "Image: fox.png" in capsys.readouterr().out


def test_missing_provider_key(monkeypatch):
    """Fail the command when the selected provider has no key."""
    monkeypatch.setattr(THE_MODULE, "POE_PROVIDER", "openai")
    monkeypatch.setattr(THE_MODULE, "OPENAI_API_KEY", None)
    monkeypatch.setattr(sys, "argv", ["poe_client.py", "--command", "a fox"])
    with pytest.raises(SystemExit) as error:
        THE_MODULE.main()
    assert error.value.code == 1


@pytest.mark.parametrize("provider,quality", [
    ("poe", None), ("poe", "high"), ("openai", None), ("openai", "high")])
def test_image_quality_cli(monkeypatch, provider, quality):
    """CLI quality overrides the provider default without changing omitted values."""
    monkeypatch.setattr(THE_MODULE, "POE_PROVIDER", provider)
    monkeypatch.setattr(THE_MODULE, "POE_API", "poe-key")
    monkeypatch.setattr(THE_MODULE, "OPENAI_API_KEY", "openai-key")
    monkeypatch.setattr(THE_MODULE, "POE_IMAGE_QUALITY", "low")
    monkeypatch.setattr(THE_MODULE, "OPENAI_IMAGE_QUALITY", "low")
    argv = ["poe_client.py", "--command", "a fox", "--image-file", "fox.png"]
    if quality is not None:
        argv.extend(["--image-quality", quality])
    monkeypatch.setattr(sys, "argv", argv)
    response = ({"data": [{"b64_json": "aW1hZ2U="}]} if provider == "openai" else
                {"choices": [{"message": {"content": "![fox](https://example.com/fox.png)"}}]})
    send = Mock(return_value=response)
    monkeypatch.setattr(THE_MODULE.POEClient, "_send_request", send)
    monkeypatch.setattr(THE_MODULE.POEClient, "download_image", Mock(return_value=b"image"))
    monkeypatch.setattr(THE_MODULE.system, "write_binary_file", Mock())
    THE_MODULE.main()
    assert send.call_args.args[0] == ("images/generations" if provider == "openai"
                                      else "chat/completions")
    assert send.call_args.args[1]["quality"] == (quality or "low")


@pytest.mark.parametrize("args", [
    ["--image-quality", "low"],
    ["--image-file", "fox.png", "--image-quality", ""]])
def test_image_quality_cli_invalid(monkeypatch, capsys, args):
    """Reject quality options that cannot be used for image generation."""
    monkeypatch.setattr(sys, "argv", ["poe_client.py", "--command", "a fox"] + args)
    with pytest.raises(SystemExit) as error:
        THE_MODULE.main()
    assert error.value.code == 1
    assert "--image-quality requires --image-file" in capsys.readouterr().err


@pytest.mark.parametrize("provider,filename,image_data,media_type", [
    ("poe", "reference.png", b"\x89PNG\r\n\x1a\nimage", "image/png"),
    ("poe", "reference.jpg", b"\xff\xd8\xffimage", "image/jpeg"),
    ("openai", "reference.jpg", b"\x89PNG\r\n\x1a\nimage", "image/png"),
    ("openai", "reference", b"RIFF\x00\x00\x00\x00WEBPimage", "image/webp")])
def test_reference_image_cli(monkeypatch, tmp_path, provider, filename, image_data, media_type):
    """Send the reference file to the selected provider's image-edit path."""
    reference = tmp_path / filename
    reference.write_bytes(image_data)
    monkeypatch.setattr(THE_MODULE, "POE_PROVIDER", provider)
    monkeypatch.setattr(THE_MODULE, "POE_API", "poe-key")
    monkeypatch.setattr(THE_MODULE, "OPENAI_API_KEY", "openai-key")
    monkeypatch.setattr(sys, "argv", [
        "poe_client.py", "--command", "change the background", "--image-file", "out.png",
        "--reference-image", str(reference), "--image-quality", "high"])
    response = ({"data": [{"b64_json": "aW1hZ2U="}]} if provider == "openai" else
                {"choices": [{"message": {"content": "![fox](https://example.com/fox.png)"}}]})
    send = Mock(return_value=response)
    monkeypatch.setattr(THE_MODULE.POEClient, "_send_request", send)
    monkeypatch.setattr(THE_MODULE.POEClient, "download_image", Mock(return_value=b"image"))
    write = Mock()
    monkeypatch.setattr(THE_MODULE.system, "write_binary_file", write)
    THE_MODULE.main()
    endpoint, payload = send.call_args.args
    data_url = f"data:{media_type};base64,{base64.b64encode(image_data).decode()}"
    if provider == "openai":
        assert endpoint == "images/edits"
        assert payload["prompt"] == "change the background"
        assert payload["images"] == [{"image_url": data_url}]
    else:
        assert endpoint == "chat/completions"
        assert payload["messages"][0]["content"] == [
            {"type": "text", "text": "change the background"},
            {"type": "image_url", "image_url": {"url": data_url}}]
    assert payload["quality"] == "high"
    write.assert_called_once_with("out.png", b"image")


@pytest.mark.parametrize("case", [
    "missing-output", "missing-input", "empty-input", "unknown-type", "missing-prompt"])
def test_reference_image_cli_invalid(monkeypatch, tmp_path, capsys, case):
    """Reject missing, empty or unusable reference files before an API call."""
    reference = tmp_path / ("reference.unknown" if case == "unknown-type" else "reference.png")
    if case in ("empty-input", "unknown-type"):
        reference.write_bytes(b"image" if case == "unknown-type" else b"")
    argv = ["poe_client.py", "--reference-image", str(reference)]
    if case != "missing-prompt":
        argv.extend(["--command", "a fox"])
    if case != "missing-output":
        argv.extend(["--image-file", "out.png"])
    monkeypatch.setattr(sys, "argv", argv)
    send = Mock()
    monkeypatch.setattr(THE_MODULE.POEClient, "_send_request", send)
    with pytest.raises(SystemExit) as error:
        THE_MODULE.main()
    assert error.value.code == 1
    assert "reference image" in capsys.readouterr().err.lower().replace("reference-image", "reference image")
    send.assert_not_called()


def test_reference_image_stdin(monkeypatch, tmp_path):
    """Use a prompt from stdin when editing a reference image."""
    reference = tmp_path / "reference.png"
    reference.write_bytes(b"\x89PNG\r\n\x1a\nimage")
    monkeypatch.setattr(THE_MODULE, "POE_PROVIDER", "openai")
    monkeypatch.setattr(THE_MODULE, "OPENAI_API_KEY", "openai-key")
    monkeypatch.setattr(sys, "argv", ["poe_client.py", "--stdio", "--image-file", "out.png",
                                      "--reference-image", str(reference)])
    monkeypatch.setattr(THE_MODULE.Main, "read_entire_input", Mock(return_value="change the sky"))
    send = Mock(return_value={"data": [{"b64_json": "aW1hZ2U="}]})
    monkeypatch.setattr(THE_MODULE.POEClient, "_send_request", send)
    monkeypatch.setattr(THE_MODULE.system, "write_binary_file", Mock())
    THE_MODULE.main()
    endpoint, payload = send.call_args.args
    assert endpoint == "images/edits"
    assert payload["prompt"] == "change the sky"


if __name__ == '__main__':
    debug.trace_current_context()
    invoke_tests(__file__)
