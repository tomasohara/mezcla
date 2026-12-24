## Development TODO notes

An optional priority is indicated by [Pn]

- [P2] Straighten out `TEMP_BASE` and `TEMP_FILE` usages.
- [P3] Add way to convert EX-comments into doctests for use with other tools.
  See https://docs.pytest.org/en/7.1.x/how-to/doctest.html
- [P4] Weed out debug.trace_fmt usages.
- [P1] Weed out lingering tpo_common usages.
- [P3] make sure try/except blocks issue warnings instead of swallowing errors (e.g., during test imports).
- [P4] Avoid use of atexit for deleting temporary files: by default they are
  put under /tmp, which gets cleaned up by the system!
- [P4] Avoid using tempfile directly: use glue_helper.get_temp_file instead.
- [P5] Drop old 'use_stdin=True' TODO comments in tests.
- [P5] Change obsolete TestIt2.test_xyz method traces to TestIt.test_xyz.
- [P3] Clarify common command line interface (CLI) usages, such as using TEMP_BASE to a fixed directory when debugging tests.
- [P3] Standardize on usage formatting (e.g., indentation): see examples/youtube_transcript.py for intentionally narrow indentation).
- [P2] Change `self.temp_file` => `self.get_temp_file()` in tests.
- [P3] Make sure scripts follow - option convention for showing usage.
- [P4] Change usage statements so that consistent indentation used (e.g., via module docstring).
- [P4] Change usage statements to use consistent capitalization.
