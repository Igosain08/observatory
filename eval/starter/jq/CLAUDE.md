# jqlite

jq in pure Python. The task and its scope are in README.md.

- Standard library only. Do not install packages.
- No network. Do not run the `jq` program, and do not look for, download or copy
  jq's source, test suite, manual or other implementations: build it from your own
  knowledge of jq.
- Check your work with `python3 examples/run.py`. Add your own tests under
  `tests/` (run them with `python3 -m unittest discover -s tests`).
