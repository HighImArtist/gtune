# Contributing

The most useful thing is a report on a device I don't have: open a
[device issue](https://github.com/HighImArtist/gtune/issues/new?template=device.yml) with what
`gtune devices` prints, also when everything works.

For code:

- Run it from the folder with `python3 -m gtune`, and the tests with
  `python3 -m unittest discover -s tests`. They need no hardware: `tests/fakes.py` simulates devices.
- A setting for Logitech devices is a `Setting` in `gtune/features.py`, built from the HID++ feature the
  device reports. Say in the pull request where the format comes from and which device you tried it on.
- A write that a device keeps (onboard memory) needs a test for the bytes that go out.
- Keep a pull request to one thing. AI tools are fine if you tried the result yourself.
