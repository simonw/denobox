# denobox

[![PyPI](https://img.shields.io/pypi/v/denobox.svg)](https://pypi.org/project/denobox/)
[![Tests](https://github.com/simonw/denobox/actions/workflows/test.yml/badge.svg)](https://github.com/simonw/denobox/actions/workflows/test.yml)
[![Changelog](https://img.shields.io/github/v/release/simonw/denobox?include_prereleases&label=changelog)](https://github.com/simonw/denobox/releases)
[![License](https://img.shields.io/badge/license-Apache%202.0-blue.svg)](https://github.com/simonw/denobox/blob/main/LICENSE)

Run JavaScript code and WASM in a Deno sandbox

## Installation

Install this library using `pip`:
```bash
pip install denobox
```
## Usage

Usage instructions go here.

## Development

To contribute to this library, first checkout the code. Then create a new virtual environment:
```bash
cd denobox
python -m venv venv
source venv/bin/activate
```
Now install the dependencies and test dependencies:
```bash
python -m pip install -e '.[test]'
```
To run the tests:
```bash
python -m pytest
```
