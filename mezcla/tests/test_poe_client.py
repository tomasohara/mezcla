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

if __name__ == '__main__':
    debug.trace_current_context()
    invoke_tests(__file__)
